"""Incomplete agent-bundled Python must fail before touching a Mesh install."""
import hashlib
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT/'distribution/mesh-platform-bootstrap-v1.py'


@pytest.fixture
def bootstrap(monkeypatch):
    spec = importlib.util.spec_from_file_location('mesh_platform_python_bootstrap', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.delenv(module._REEXEC_DIGEST, raising=False)
    return module


class Reexecuted(Exception):
    pass


def test_complete_current_python_requires_no_fallback_or_mutation(bootstrap):
    result = SimpleNamespace(returncode=0, stdout=bootstrap._PYTHON_READY+'\n')
    with patch.object(bootstrap.subprocess, 'run', return_value=result) as run, \
         patch.object(bootstrap.os, 'execve') as execute, \
         patch.object(bootstrap, '_standard_pythons') as alternatives, \
         patch.object(bootstrap.Path, 'mkdir') as mkdir:
        bootstrap.ensure_python_runtime()
    assert run.call_args.args[0][:3] == [bootstrap.sys.executable, '-I', '-c']
    assert 'import venv, ensurepip, mmap, ssl, zlib' in run.call_args.args[0][3]
    assert run.call_args.kwargs['timeout'] == 15
    assert 'shell' not in run.call_args.kwargs
    alternatives.assert_not_called()
    execute.assert_not_called()
    mkdir.assert_not_called()


def test_incomplete_bundled_python_reexecutes_same_helper_and_arguments(bootstrap, monkeypatch):
    monkeypatch.setattr(bootstrap.sys, "executable", "/embedded/python3")
    monkeypatch.setattr(bootstrap, '_standard_pythons', lambda: iter(['/usr/bin/python3']))
    monkeypatch.setattr(bootstrap.sys, 'argv', [str(HELPER), '--platform', 'hermes', '--prime', 'default',
        '--enrollment-file', '/private/request.json', '--workspace', '/existing/workspace'])
    monkeypatch.setenv('PYTHONHOME', '/embedded/python')
    monkeypatch.setenv('PYTHONPATH', '/embedded/modules')
    monkeypatch.setenv('NATIVE_AUTH_REFERENCE', 'preserved')
    probes = []
    def probe(args, **kwargs):
        probes.append(args[0])
        return SimpleNamespace(returncode=0 if args[0] == '/usr/bin/python3' else 1,
            stdout=bootstrap._PYTHON_READY if args[0] == '/usr/bin/python3' else '', stderr='missing mmap')
    with patch.object(bootstrap.subprocess, 'run', side_effect=probe), \
         patch.object(bootstrap.os, 'execve', side_effect=Reexecuted) as execute, \
         patch.object(bootstrap.Path, 'mkdir') as mkdir:
        with pytest.raises(Reexecuted):
            bootstrap.ensure_python_runtime()
    executable, argv, env = execute.call_args.args
    assert executable == '/usr/bin/python3'
    assert argv == [executable, str(HELPER), *bootstrap.sys.argv[1:]]
    assert env[bootstrap._REEXEC_DIGEST] == hashlib.sha256(HELPER.read_bytes()).hexdigest()
    assert 'PYTHONHOME' not in env and 'PYTHONPATH' not in env
    assert env['NATIVE_AUTH_REFERENCE'] == 'preserved'
    assert probes == [bootstrap.sys.executable, '/usr/bin/python3']
    mkdir.assert_not_called()


def test_no_qualified_fallback_preserves_existing_private_config_and_sources(bootstrap, monkeypatch, tmp_path):
    install = tmp_path/'.progretech-mesh/platform'
    install.mkdir(parents=True)
    config = install/'connector.json'
    source = install/'source.py'
    config.write_bytes(b'private existing credential fixture')
    source.write_bytes(b'working source fixture')
    before = {path: path.read_bytes() for path in (config, source)}
    monkeypatch.setattr(bootstrap, '_standard_pythons', lambda: iter(['/usr/bin/python3', '/usr/local/bin/python3']))
    with patch.object(bootstrap.subprocess, 'run', return_value=SimpleNamespace(returncode=1, stdout='', stderr='missing mmap')), \
         patch.object(bootstrap.os, 'execve') as execute, \
         patch.object(bootstrap, 'build_opener') as network, \
         patch.object(bootstrap, 'private') as write_config:
        with pytest.raises(SystemExit, match='complete Python 3.10.*no Mesh|complete Python 3.10') as error:
            bootstrap.main()
    assert 'No Mesh source, private configuration, or working service was changed.' in str(error.value)
    assert {path: path.read_bytes() for path in before} == before
    execute.assert_not_called()
    network.assert_not_called()
    write_config.assert_not_called()


def test_reexec_guard_prevents_fallback_loop(bootstrap, monkeypatch):
    monkeypatch.setenv(bootstrap._REEXEC_DIGEST, hashlib.sha256(HELPER.read_bytes()).hexdigest())
    with patch.object(bootstrap, '_qualified_python', return_value=False), \
         patch.object(bootstrap, '_standard_pythons') as alternatives:
        with pytest.raises(SystemExit, match='complete Python 3.10'):
            bootstrap.ensure_python_runtime()
    alternatives.assert_not_called()


def test_reexec_verifies_same_helper_bytes_before_preflight(bootstrap, monkeypatch):
    monkeypatch.setenv(bootstrap._REEXEC_DIGEST, '0'*64)
    with patch.object(bootstrap, '_qualified_python') as probe:
        with pytest.raises(SystemExit, match='changed during Python selection'):
            bootstrap.ensure_python_runtime()
    probe.assert_not_called()


def test_probe_timeout_or_failed_exec_does_not_install_or_change_services(bootstrap, monkeypatch):
    import subprocess
    with patch.object(bootstrap.subprocess, 'run', side_effect=subprocess.TimeoutExpired('python', 15)):
        assert not bootstrap._qualified_python('/some/python')
    monkeypatch.setattr(bootstrap, '_standard_pythons', lambda: iter(['/usr/bin/python3']))
    with patch.object(bootstrap, '_qualified_python', side_effect=[False, True]), \
         patch.object(bootstrap.os, 'execve', side_effect=OSError('gone')):
        with pytest.raises(SystemExit, match='complete Python 3.10'):
            bootstrap.ensure_python_runtime()


def test_candidate_discovery_deduplicates_embedded_python_and_never_uses_shell(bootstrap, monkeypatch, tmp_path):
    embedded = tmp_path/'embedded'
    standard = tmp_path/'python3'
    embedded.write_text('fixture')
    standard.write_text('fixture')
    monkeypatch.setattr(bootstrap.sys, 'executable', str(embedded))
    monkeypatch.setattr(bootstrap.sys, '_base_executable', str(embedded))
    monkeypatch.setattr(bootstrap.shutil, 'which', lambda name: str(standard))
    paths = list(bootstrap._standard_pythons())
    assert paths.count(str(standard)) == 1
    assert str(embedded) not in paths


def test_real_current_python_preflight_exercises_required_standard_library(bootstrap):
    # This host's interpreter is a real qualification check, without creating
    # environments, installing packages or contacting the network.
    assert bootstrap._qualified_python(bootstrap.sys.executable)
