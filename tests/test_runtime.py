"""The environment flag must select the right security boundary and fail closed."""
from musicalot.cli import main


def test_default_local_ignores_hosting_port_and_keeps_loopback(tmp_path,monkeypatch):
    import uvicorn
    calls=[]
    monkeypatch.delenv('MUSICALOT_ENV',raising=False)
    monkeypatch.setenv('PORT','10000')
    monkeypatch.setattr(uvicorn,'run',lambda app,**kwargs:calls.append((app,kwargs)))
    assert main(['--data-dir',str(tmp_path/'data'),'serve'])==0
    assert calls[0][1]['host']=='127.0.0.1' and calls[0][1]['port']==8765
    calls[0][0].state.executor.shutdown(wait=True)


def test_production_flag_uses_public_factory_and_hosting_port(monkeypatch):
    import uvicorn
    calls=[]
    monkeypatch.setenv('MUSICALOT_ENV','production')
    monkeypatch.setenv('PORT','10001')
    monkeypatch.setattr(uvicorn,'run',lambda app,**kwargs:calls.append((app,kwargs)))
    assert main(['serve'])==0
    assert calls[0][0]=='musicalot.public:create_public_app'
    assert calls[0][1]['factory'] and calls[0][1]['host']=='0.0.0.0'
    assert calls[0][1]['port']==10001 and calls[0][1]['workers']==1


def test_invalid_environment_never_falls_back_to_local(monkeypatch):
    import uvicorn
    monkeypatch.setenv('MUSICALOT_ENV','prodution')
    monkeypatch.setattr(uvicorn,'run',lambda *args,**kwargs:(_ for _ in ()).throw(AssertionError('Unexpected server')))
    assert main(['serve'])==1


def test_explicit_port_takes_priority_and_production_alias_still_works(monkeypatch):
    import uvicorn
    calls=[]
    monkeypatch.setenv('MUSICALOT_ENV','local')
    monkeypatch.setenv('PORT','10000')
    monkeypatch.setattr(uvicorn,'run',lambda app,**kwargs:calls.append(kwargs))
    assert main(['production','--port','12345'])==0
    assert calls[0]['port']==12345 and calls[0]['host']=='0.0.0.0'
