"""Public entry point: Google identity, secure sessions and isolated local engines."""
from __future__ import annotations

import base64
import hashlib
import html
import re
import secrets
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth import normalize_token
from .deployment import PublicSettings
from .files import now
from .official_youtube import OfficialYouTube
from .persistence import PersistentStore, Repository
from .web import create_app as local_engine
from .youtube import TimeoutSession

COOKIE = '__Host-musicalot'
STATIC = Path(__file__).parent / 'static'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class BoundedExecutor:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='public-import')
        self.slots = threading.BoundedSemaphore(20)

    def submit(self, function):
        if not self.slots.acquire(blocking=False):
            raise ValueError('A fila está cheia.')
        def run():
            try:
                function()
            finally:
                self.slots.release()
        try:
            return self.pool.submit(run)
        except Exception:
            self.slots.release()
            raise

    def shutdown(self):
        self.pool.shutdown(wait=True)


class RateLimits:
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = OrderedDict()

    def check(self, key, maximum, seconds):
        with self.lock:
            current = time.monotonic()
            values = self.entries.pop(key,deque())
            while values and values[0] <= current-seconds:
                values.popleft()
            allowed = len(values)<maximum
            if allowed:
                values.append(current)
            self.entries[key] = values
            while len(self.entries)>10000:
                self.entries.popitem(last=False)
            return allowed


class Tenants:
    def __init__(self, settings, repository, executor):
        self.settings, self.repository, self.executor = settings,repository,executor
        self.lock, self.apps = threading.RLock(), OrderedDict()

    def app(self, uid):
        if not re.fullmatch('[0-9a-f]{64}',uid):
            raise HTTPException(401,'Entre novamente com Google.')
        with self.lock:
            if uid in self.apps:
                result = self.apps.pop(uid)
                self.apps[uid] = result
                return result
            if len(self.apps)>=64:
                idle = next((key for key,app in self.apps.items() if not app.state.busy()),None)
                if idle is None:
                    raise HTTPException(503,'O serviço está ocupado. Tente em alguns instantes.')
                self.apps.pop(idle)
            store = PersistentStore(self.repository,uid,self.settings.cache_dir / uid / 'data', self.settings.oauth_config)
            app = local_engine(store.directory,store_override=store,shared_executor=self.executor,
                               local_security=False,max_tasks=self.settings.max_tasks,max_tracks=2000,
                               max_upload_bytes=self.settings.max_upload_bytes)
            self.apps[uid] = app
            return app

    def cancel(self):
        with self.lock:
            for app in self.apps.values():
                app.state.cancel_all()


class MemoryToken:
    def __init__(self, value):
        self.value = value
    def load(self):
        return self.value
    def save(self, value):
        self.value = value


class BodyLimit:
    def __init__(self, app, maximum):
        self.app,self.maximum = app,maximum

    async def __call__(self, scope, receive, send):
        if scope['type']!='http':
            return await self.app(scope,receive,send)
        size = 0
        async def bounded_receive():
            nonlocal size
            message = await receive()
            size += len(message.get('body',b''))
            if size>self.maximum:
                raise HTTPException(413,'Arquivo excede o limite desta instalação.')
            return message
        await self.app(scope,bounded_receive,send)


def create_public_app(settings=None, *, repository=None, google_session=None):
    settings = settings or PublicSettings.from_env()
    repository = repository or Repository(settings.encryption_key,database_url=settings.database_url)
    google = google_session or TimeoutSession()
    settings.cache_dir.mkdir(parents=True,exist_ok=True,mode=0o700)
    executor, limits = BoundedExecutor(), RateLimits()
    tenants = Tenants(settings,repository,executor)

    @asynccontextmanager
    async def lifespan(app):
        await run_in_threadpool(repository.acquire_runtime)
        try:
            yield
        finally:
            tenants.cancel()
            await run_in_threadpool(executor.shutdown)
            await run_in_threadpool(repository.close)

    app = FastAPI(title='Musicalot',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=[urlsplit(settings.origin).hostname])
    app.add_middleware(BodyLimit,maximum=settings.max_upload_bytes+65536)

    def issue_session(uid=None):
        token, csrf = secrets.token_urlsafe(48),secrets.token_urlsafe(32)
        repository.cleanup_sessions()
        repository.new_session(digest(token),csrf,uid,time.time()+(7*86400 if uid else 900))
        return token,{'id':digest(token),'csrf':csrf,'uid':uid}

    def cookie(response, token):
        response.set_cookie(COOKIE,token,max_age=7*86400,secure=True,httponly=True,samesite='lax',path='/')

    def ensure_session(request):
        if request.state.session:
            return None,request.state.session
        return issue_session()

    def require_user(request):
        session = request.state.session
        if not session or not session['uid']:
            raise HTTPException(401,'Entre com Google para usar o Musicalot.')
        return session

    def authorization_url(state, verifier):
        query = {'client_id':settings.client_id,'redirect_uri':settings.origin+'/api/auth/callback','response_type':'code',
            'scope':'openid https://www.googleapis.com/auth/youtube','access_type':'offline','prompt':'consent select_account',
            'state':state,'code_challenge':base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode(),
            'code_challenge_method':'S256'}
        return 'https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(query)

    @app.middleware('http')
    async def security(request, call_next):
        path = request.url.path
        request.state.session = None
        if path.startswith('/api/') or path=='/':
            token = request.cookies.get(COOKIE,'')
            if token and len(token)<=100:
                request.state.session = await run_in_threadpool(repository.session,digest(token))
            if request.method not in ('GET','HEAD','OPTIONS'):
                session = request.state.session
                supplied = request.headers.get('X-Musicalot-Token','')
                if not session or not secrets.compare_digest(supplied,session['csrf']):
                    return JSONResponse({'detail':'Recarregue a página para autorizar esta ação.'},status_code=403)
                if request.headers.get('origin') not in (None,settings.origin):
                    return JSONResponse({'detail':'Origem não permitida.'},status_code=403)
            if path.startswith('/api/'):
                key = request.state.session['id'] if request.state.session else request.client.host
                if not limits.check(('api',key),240,60):
                    return JSONResponse({'detail':'Aguarde alguns instantes antes de tentar novamente.'},status_code=429,headers={'Retry-After':'60'})
            if request.method=='POST' and path in ('/api/exports','/api/imports'):
                session = request.state.session
                if session and not limits.check(('create',session['uid']),10,3600):
                    return JSONResponse({'detail':'Limite de novas operações nesta hora. Seu histórico permanece salvo.'},status_code=429)
            length = request.headers.get('content-length')
            if length and (not length.isdigit() or int(length)>settings.max_upload_bytes+65536):
                return JSONResponse({'detail':'Arquivo excede o limite desta instalação.'},status_code=413)
        try:
            response = await call_next(request)
        except Exception:
            return JSONResponse({'detail':'O serviço está temporariamente indisponível. Tente novamente.'},status_code=503)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
            'Strict-Transport-Security':'max-age=31536000',
            'Content-Security-Policy':"default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        return response

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({'detail':'Não foi possível concluir a operação. Confira a configuração e tente novamente.'},status_code=400)

    @app.get('/healthz')
    def health():
        return {'status':'ok'}

    @app.api_route('/robots.txt', methods=['GET', 'HEAD'], include_in_schema=False)
    def robots():
        return PlainTextResponse('User-agent: *\nDisallow: /api/\n')

    @app.get('/readyz')
    def ready():
        try:
            repository.assert_owner()
            with repository.connection() as db:
                db.execute('SELECT 1')
            return {'status':'ready'}
        except Exception:
            return JSONResponse({'status':'unavailable'},status_code=503)

    @app.get('/')
    def index(request: Request):
        token,_ = ensure_session(request)
        markup = (STATIC/'index.html').read_text(encoding='utf-8-sig')
        markup = markup.replace('id="public-policy" hidden','id="public-policy"')
        if settings.verification:
            markup = markup.replace('</head>',f'<meta name="google-site-verification" content="{settings.verification}"></head>')
        response = HTMLResponse(markup)
        if token:
            cookie(response,token)
        return response

    @app.get('/api/config')
    def config(request: Request):
        token,session = ensure_session(request)
        if session['uid']:
            result = tenants.app(session['uid']).state.config_view()
        else:
            result = {'oauth_configured':True,'oauth_method':'web','connected':False,'tokens_saved':False,'account':None,'auth':{'stage':'idle'}}
        result |= {'csrf':session['csrf'],'mode':'public','logged_in':bool(session['uid']),
                   'account_id':session['uid'],'operator_configurable':False,'quota_shared':True,'max_upload_bytes':settings.max_upload_bytes,'max_tracks':2000}
        pending = repository.pending_flow(session['id'])
        if pending:
            result['auth'] = {'stage':'verifying'} if pending[0].startswith('consumed:') else {'stage':'waiting','url':authorization_url(*pending)}
        response = JSONResponse(result)
        if token:
            cookie(response,token)
        return response

    @app.post('/api/auth/start')
    def login(request: Request):
        session = request.state.session
        if not limits.check(('login',request.client.host),30,600):
            raise HTTPException(429,'Aguarde alguns minutos antes de iniciar outro login.')
        state,verifier = secrets.token_urlsafe(32),secrets.token_urlsafe(64)
        repository.flow(session['id'],state,verifier)
        return {'stage':'waiting','method':'browser','url':authorization_url(state,verifier)}

    @app.get('/api/auth/callback')
    def callback(request: Request, state: str='', code: str='', error: str=''):
        session = request.state.session
        try:
            if not session or not state or len(state)>200 or len(code)>8192:
                raise ValueError()
            verifier = repository.flow(session['id'],state)
            if not verifier or error or not code:
                raise ValueError()
            response = google.post('https://oauth2.googleapis.com/token',data={'client_id':settings.client_id,
                'client_secret':settings.client_secret,'code':code,'code_verifier':verifier,
                'redirect_uri':settings.origin+'/api/auth/callback','grant_type':'authorization_code'},timeout=30)
            if response.status_code!=200:
                raise ValueError()
            token = normalize_token(response.json())
            response = google.get('https://openidconnect.googleapis.com/v1/userinfo',headers={'Authorization':'Bearer '+token['access_token']},timeout=30)
            if response.status_code!=200:
                raise ValueError()
            subject = response.json().get('sub')
            if not isinstance(subject,str) or not re.fullmatch('[A-Za-z0-9_-]{1,255}',subject):
                raise ValueError()
            account = OfficialYouTube(Path('unused'),google,config=settings.oauth_config,token_store=MemoryToken(token)).account()
            channel = account.get('channelId')
            if not channel or not repository.finish_flow(session['id'],state):
                raise ValueError()
            uid = digest(subject+':'+channel)
            repository.enable_user(uid)
            user_app = tenants.app(uid)
            user_app.state.store.token_store.save(token)
            user_app.state.store.put('settings','google-account',{'name':account['accountName'],'handle':account['channelHandle'],'checked_at':now()})
            new_token,_ = issue_session(uid)
            repository.demote_session(session['id'])
            result = RedirectResponse('/static/auth-result.html?status=connected',status_code=303)
            cookie(result,new_token)
            return result
        except Exception:
            if session:
                repository.finish_flow(session['id'],state)
            return RedirectResponse('/static/auth-result.html?status=failed',status_code=303)

    @app.post('/api/auth/cancel')
    def cancel(request: Request):
        repository.cancel_flow(request.state.session['id'])
        return {'ok':True}

    @app.post('/api/auth/disconnect')
    def logout(request: Request):
        repository.remove_session(request.state.session['id'])
        token,_ = issue_session()
        result = JSONResponse({'ok':True})
        cookie(result,token)
        return result

    @app.post('/api/auth/client')
    def no_client_upload():
        raise HTTPException(404,'A configuração Google é feita por quem mantém o site.')

    @app.post('/api/account/delete')
    def delete(request: Request):
        session = require_user(request)
        user_app = tenants.app(session['uid'])
        if user_app.state.busy():
            user_app.state.cancel_all()
            raise HTTPException(409,'Aguardando a pausa das operações. Tente excluir novamente em alguns instantes.')
        token = user_app.state.store.token_store.load()
        if token:
            try:
                response = google.post('https://oauth2.googleapis.com/revoke',data={'token':token['refresh_token']},timeout=30)
                if response.status_code not in (200,400):
                    raise ValueError()
            except Exception:
                raise HTTPException(503,'Não foi possível revogar o acesso Google. Tente excluir novamente em alguns instantes.') from None
        repository.delete_user(session['uid'])
        with tenants.lock:
            tenants.apps.pop(session['uid'],None)
        # Cached files are private, but must disappear with the durable records as well.
        import shutil
        cache = (settings.cache_dir/session['uid']).resolve()
        if cache.parent != settings.cache_dir.resolve():
            raise HTTPException(500,'Falha ao conferir o diretório de dados.')
        shutil.rmtree(cache,ignore_errors=False)
        new_token,_ = issue_session()
        result = JSONResponse({'ok':True})
        cookie(result,new_token)
        return result

    def policy(title, paragraphs):
        content = ''.join(
            '<h2>'+html.escape(paragraph[0])+'</h2><p>'+html.escape(paragraph[1])+'</p>'
            if isinstance(paragraph, tuple) else '<p>'+html.escape(paragraph)+'</p>'
            for paragraph in paragraphs
        )
        content += '<p><a href="https://www.youtube.com/t/terms">Termos do YouTube</a> · <a href="https://policies.google.com/privacy">Privacidade do Google</a> · <a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data Policy</a> · <a href="https://myaccount.google.com/permissions">Revogar acesso Google</a></p>'
        return HTMLResponse('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>'+title+' — Musicalot</title><link rel="icon" type="image/svg+xml" href="/static/favicon.svg"><link rel="stylesheet" href="/static/style.css?v=5"></head><body><main class="card policy"><h1>'+title+'</h1>'+content+'<p><a href="/">Voltar ao Musicalot</a></p></main></body></html>')

    @app.get('/privacy')
    def privacy():
        return policy('Política de Privacidade do Musicalot',[
            'Esta política descreve como o site Musicalot transfere playlists do Spotify para o YouTube Music. O Musicalot usa os Serviços da API do YouTube para consultar o canal conectado e criar playlists na conta autorizada.',
            ('Dados de login e autorização',
             'Ao entrar pelo Google, recebemos um identificador da conta e consultamos o identificador, o nome e o @ do canal do YouTube. Combinamos os identificadores em uma chave de conta para separar o histórico de cada usuário e usamos o nome e o @ para mostrar a conta conectada. Sua senha é informada ao Google. O Musicalot recebe tokens de acesso e renovação para usar a autorização concedida.'),
            ('Playlists e arquivos',
             'Recebemos o link público do Spotify ou o arquivo CSV ou JSON que você enviar. Guardamos os metadados das faixas, as sugestões de correspondência, suas escolhas e o progresso das operações. Esses registros permitem revisar versões, baixar relatórios e retomar uma transferência interrompida.'),
            ('Como usamos a permissão do YouTube',
             'Quando você confirma uma transferência, usamos a autorização para criar uma playlist privada e adicionar as músicas escolhidas. Consultamos a playlist criada para conferir o conteúdo e retomar o progresso sem repetir inserções confirmadas. Guardamos o identificador e o link da playlist junto ao histórico.'),
            ('Cookies e dados técnicos',
             'Um cookie de sessão mantém sua conexão com o site. Antes do login, a sessão dura até 15 minutos. Depois do login, dura até sete dias. A aba guarda o identificador da operação selecionada para restaurar a tela. O servidor também usa o endereço IP para limitar tentativas de login.'),
            ('Armazenamento e compartilhamento',
             'Os tokens do Google são criptografados no banco. O Render hospeda o aplicativo e o Supabase hospeda o banco privado com os registros, arquivos e dados de sessão. O Google processa o login e recebe as solicitações feitas ao YouTube para executar a transferência. O Spotify recebe consultas para ler a playlist pública indicada. O Musicalot não vende dados pessoais nem os usa para publicidade ou treinamento de modelos. O uso de dados recebidos das APIs do Google segue a Google API Services User Data Policy, incluindo os requisitos de Limited Use.'),
            ('Retenção, exclusão e revogação',
             'Sair encerra a sessão deste navegador e preserva as operações salvas para uso posterior. Para remover seu histórico, arquivos e tokens do Musicalot, entre na conta e escolha Excluir meus dados no rodapé. Se houver uma operação ativa, o site pede que você aguarde a pausa e confirme a exclusão novamente. A exclusão solicita ao Google a revogação da autorização. As playlists já criadas permanecem na sua conta do YouTube. Um marcador técnico de exclusão, sem tokens nem arquivos, pode permanecer para impedir que uma operação atrasada recrie dados apagados.'),
            ('Como falar com o responsável',
             'Você também pode revogar a permissão nas configurações da Conta Google pelo link abaixo. Para pedir ajuda com exclusão, inclusive se não conseguir mais entrar no Musicalot, ou para esclarecer dúvidas sobre privacidade, escreva para '+settings.contact_email+'.'),
        ])

    @app.get('/terms')
    def terms():
        return policy('Condições de uso',[
            'Este serviço é um beta público gratuito. Use somente playlists e contas às quais você tenha acesso legítimo.',
            'Ao usar o Musicalot, você concorda em seguir os Termos de Serviço do YouTube, disponíveis no link abaixo.',
            'O matching é aproximado. Confira as músicas e versões antes de confirmar a criação. A cota Google é compartilhada pelo site e pode interromper transferências até sua renovação.',
            'A hospedagem gratuita pode suspender por inatividade. O progresso confirmado permanece no banco; operações interrompidas exigem retomada e conferência. Não há garantia de disponibilidade contínua.',
            'O Musicalot não é afiliado ao Spotify, YouTube ou Google. Dúvidas e suporte: '+settings.contact_email,
        ])

    app.mount('/static',StaticFiles(directory=STATIC),name='static')

    class TenantRouter:
        async def __call__(self, scope, receive, send):
            if scope['type']=='websocket':
                return await send({'type':'websocket.close','code':1008})
            session = scope.get('state',{}).get('session')
            if not session or not session['uid']:
                return await JSONResponse({'detail':'Entre com Google para continuar.'},status_code=401)(scope,receive,send)
            child = await run_in_threadpool(tenants.app,session['uid'])
            return await child(scope,receive,send)

    app.mount('/',TenantRouter())
    app.state.repository,app.state.tenants,app.state.settings = repository,tenants,settings
    return app
