# Prints the folder of Unreal Engine 5.8, or nothing. The real one is in the plugin, because doctor uses it too.
& (Join-Path $PSScriptRoot '..\Plugins\MangoMotion\Content\Python\Tracker\find_unreal.ps1') @args
exit $LASTEXITCODE
