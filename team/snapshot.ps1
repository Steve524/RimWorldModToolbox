<#
.SYNOPSIS
  Backwards-compatible wrapper around team\snapshot.py.
  Prefer calling: python TOOLBOX\team\snapshot.py -Mod <mod> ...
#>
& python (Join-Path $PSScriptRoot 'snapshot.py') @args
exit $LASTEXITCODE
