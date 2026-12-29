"""Optional Star Citizen telemetry session; no persistent Windows changes."""
import os, subprocess
from pathlib import Path
def start_session(profile):
    task=Path(os.environ['WINDIR'])/'System32/tasklist.exe'
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    try:
        for name in ('StarCitizen.exe','RSI Launcher.exe'):
            result=subprocess.run([str(task),'/FI','IMAGENAME eq '+name,'/FO','CSV','/NH'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=4,creationflags=flags)
            if result.returncode!=0:return 'Could not verify whether RSI is closed; no changes made.'
            if any(line.casefold().startswith(('"'+name+'"').casefold()) for line in result.stdout.splitlines()):
                return 'Exit Star Citizen and fully quit the RSI Launcher first. Nothing was closed for you.'
        home=Path(os.environ['ProgramFiles'])/'Roberts Space Industries/RSI Launcher/RSI Launcher.exe'
        if not home.is_file():return 'Could not find the RSI Launcher in its standard installation folder.'
        env=os.environ.copy();env['GRPC_CLIENT_SERVER_ENABLED']='true'
        subprocess.Popen([str(home)],cwd=home.parent,env=env)
        (Path(profile)/'flightdeck_all_states_preview.enabled').touch(exist_ok=True)
    except (OSError,KeyError,subprocess.TimeoutExpired):
        return 'Could not start the telemetry session. Your current settings were not changed.'
    return 'RSI Launcher opened with telemetry for this session. Press Play when ready.'
def disable(profile):
    (Path(profile)/'flightdeck_all_states_preview.enabled').unlink(missing_ok=True)
    return 'Flight Deck telemetry display is off. Existing game and pairing settings are unchanged.'

