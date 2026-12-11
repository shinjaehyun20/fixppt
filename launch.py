"""Create the app environment and run the local entry point."""
from pathlib import Path
from datetime import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import venv
import webbrowser
from threading import Event, Thread

ROOT = Path(__file__).resolve().parent

def process_created(pid):
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    creation, exit_time, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
    try:
        if not kernel.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                                      ctypes.byref(kernel_time), ctypes.byref(user_time)):
            return None
        return (creation.dwHighDateTime << 32) | creation.dwLowDateTime
    finally:
        kernel.CloseHandle(handle)

def terminate_tree(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        process.terminate()

def stop_owned_launchers():
    for state_path in (ROOT / 'logs').glob('desktop_*.json'):
        state = json.loads(state_path.read_text(encoding='utf-8'))
        pid = state['launcher_pid']
        expected = state.get('launcher_created')
        if os.name == 'nt' and expected is not None and process_created(pid) == expected:
            (ROOT / 'logs' / ('stop_' + str(pid))).touch()
            for _ in range(150):
                if not state_path.exists():
                    break
                time.sleep(.1)
            else:
                print('서버 종료를 확인할 수 없습니다.')
                return 1
        else:
            state_path.unlink(missing_ok=True)
    return 0

def browser_executable():
    if os.name != 'nt':
        return None
    for base in [os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'),
                 os.environ.get('LOCALAPPDATA')]:
        if not base:
            continue
        for relative in ['Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe']:
            candidate = Path(base) / relative
            if candidate.is_file():
                return candidate
    return None

def main():
    os.chdir(ROOT)
    logs = ROOT / 'logs'
    logs.mkdir(exist_ok=True)
    if '--stop' in sys.argv:
        return stop_owned_launchers()
    temporary = logs / 'tmp'
    temporary.mkdir(exist_ok=True)
    os.environ.update(TEMP=str(temporary), TMP=str(temporary), TMPDIR=str(temporary),
                      PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1')
    config = json.loads((ROOT / 'desktop.json').read_text(encoding='utf-8'))
    log_path = logs / datetime.now().strftime('run_%Y%m%d_%H%M%S.log')
    with log_path.open('a', encoding='utf-8', buffering=1) as log:
        def message(line):
            print(line, flush=True)
            log.write(line + '\n')
        environment = ROOT / '.venv'
        python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        if not python.exists():
            message('Python 환경을 준비합니다.')
            venv.create(environment, with_pip=True)
        fingerprint = hashlib.sha256((ROOT / 'pyproject.toml').read_bytes()).hexdigest()
        marker = environment / '.desktop-installed'
        if not marker.exists() or marker.read_text() != fingerprint:
            message('의존성을 설치합니다.')
            with subprocess.Popen([str(python), '-m', 'pip', 'install', '-e', str(ROOT)],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding='utf-8', errors='replace') as install:
                for line in install.stdout:
                    message(line.rstrip())
                if install.wait():
                    return 1
            marker.write_text(fingerprint)
        command = config['command']
        if not command:
            arguments = [arg for arg in sys.argv[1:] if arg != '--no-browser']
            spec = (arguments[0] if arguments else
                    input('JSON 화면 명세 경로 (Enter는 샘플) > ').strip().strip('"'))
            spec = spec or 'samples/spec.sample.json'
            template = input('마스터 PPTX 경로 (Enter는 샘플) > ').strip().strip('"')
            if not template:
                template = 'logs/master.pptx'
                subprocess.run([str(python), 'samples/make_master.py', template], check=True)
            output = input('출력 PPTX 경로 (Enter는 out/storyboard.pptx) > ').strip().strip('"')
            output = output or 'out/storyboard.pptx'
            result = subprocess.run([str(python), '-m', 'sbc', 'build', spec, '--template',
                                     template, '-o', output, '--with-flow'],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding='utf-8', errors='replace')
            message(result.stdout)
            return result.returncode
        message(config['name'] + ' · 앱 창을 닫으면 서버도 종료합니다.')
        process = subprocess.Popen([str(python), *command], stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True,
                                   encoding='utf-8', errors='replace')
        state = logs / ('desktop_' + str(os.getpid()) + '.json')
        opened = False
        browser = None
        browser_closed = Event()
        stop_requested = Event()
        stop_path = logs / ('stop_' + str(os.getpid()))
        stop_path.unlink(missing_ok=True)
        def wait_for_stop():
            while process.poll() is None:
                if stop_path.exists():
                    stop_requested.set()
                    terminate_tree(process)
                    break
                time.sleep(.2)
        Thread(target=wait_for_stop, daemon=True).start()
        try:
            for line in process.stdout:
                message(line.rstrip())
                match = re.search(r'http://127\.0\.0\.1:\d+', line)
                if match and not opened:
                    url = match.group()
                    with urllib.request.urlopen(url, timeout=10) as response:
                        if response.status != 200:
                            raise RuntimeError('시작 응답을 확인할 수 없습니다.')
                    details = {'launcher_pid': os.getpid(), 'launcher_created': process_created(os.getpid()),
                               'server_pid': process.pid, 'url': url}
                    message('실행 주소 ' + url)
                    if '--no-browser' not in sys.argv:
                        executable = browser_executable()
                        if executable:
                            profile = logs / ('browser-profile-' + str(os.getpid()))
                            browser = subprocess.Popen([str(executable), '--app=' + url,
                                '--user-data-dir=' + str(profile), '--no-first-run', '--no-default-browser-check'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                            details['browser_pid'] = browser.pid
                            def wait_for_browser():
                                browser.wait()
                                browser_closed.set()
                                terminate_tree(process)
                            Thread(target=wait_for_browser, daemon=True).start()
                        else:
                            message('서버 종료 명령 · run.bat --stop')
                            webbrowser.open(url)
                    state.write_text(json.dumps(details), encoding='utf-8')
                    opened = True
            result = process.wait()
            return 0 if browser_closed.is_set() or stop_requested.is_set() else result
        except KeyboardInterrupt:
            return 0
        finally:
            if process.poll() is None:
                terminate_tree(process)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            state.unlink(missing_ok=True)
            stop_path.unlink(missing_ok=True)
            if browser and browser.poll() is None:
                terminate_tree(browser)
            message('서버를 종료했습니다.')

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        print('실행 오류 · ' + str(error), file=sys.stderr)
        raise SystemExit(1)
