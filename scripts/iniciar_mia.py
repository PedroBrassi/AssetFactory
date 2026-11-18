"""Start installed MIA explicitly; setup and diagnostics never start servers."""
import subprocess
from services.settings import get_settings


def main():
    config=get_settings().data['mia']
    python=config['python'] or './miniforge3/envs/'+config['environment']+'/bin/python'
    directory=config['app_dir'] or '~/Make-It-Animatable'
    command=['wsl.exe','-d',config['distribution'],'--cd','~','--exec','env','HF_HUB_OFFLINE=1']
    if config['hf_home']:command+=['HF_HOME='+config['hf_home']]
    code='import os,sys,runpy; os.chdir(os.path.expanduser(sys.argv[1])); sys.path.insert(0,os.getcwd()); runpy.run_path("app_v2.py",run_name="__main__")'
    command += [python,'-c',code,directory]
    subprocess.run(command,check=True)


if __name__=='__main__':main()
