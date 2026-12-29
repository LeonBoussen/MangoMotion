#!/bin/bash
# usage: run_ue_script.sh PROJECT.uproject SCRIPT.py [--gpu]      (parameters: env vars VMH_*, see each script)
# default: headless, editor exits when the script returns.
# --gpu: offscreen rendering; editor keeps ticking, the script must call unreal.SystemLibrary.quit_editor() itself.
UE="${UE_ROOT:-C:/Program Files/Epic Games/UE_5.8}"
PROJ="$1"; SCRIPT="$2"
if [ "$3" = "--gpu" ]; then MODE=(-RenderOffscreen "-ExecCmds=py $SCRIPT"); else MODE=(-nullrhi "-ExecutePythonScript=$SCRIPT"); fi
# -NoMetaHumanAccountPortalLoginFallback: never pop up an Epic login page
# Git Bash would turn VMH_* values like /Game/x into C:/Program Files/Git/Game/x
export MSYS2_ENV_CONV_EXCL="VMH_${MSYS2_ENV_CONV_EXCL:+;$MSYS2_ENV_CONV_EXCL}"
env "UE-LocalDataCachePath=${UE_DDC:-$(cd "$(dirname "$0")/../../.." && pwd -W)/_ddc}" "$UE/Engine/Binaries/Win64/UnrealEditor-Cmd.exe" "$PROJ" \
  "${MODE[@]}" -unattended -nosplash -nopause -NoSound -stdout -FullStdOutLogOutput -NoMetaHumanAccountPortalLoginFallback
