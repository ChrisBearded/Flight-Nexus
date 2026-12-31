param([Parameter(Mandatory=$true)][string]$Wrapper,[Parameter(Mandatory=$true)][string]$ExpectedSha,[Parameter(Mandatory=$true)][string]$ConfigSha,[switch]$CompileFixture)
$ErrorActionPreference='Stop'
$here=$PSScriptRoot
$wrapper=(Resolve-Path -LiteralPath $Wrapper).Path
$config=$wrapper+'.config'
if($ExpectedSha -notmatch '^[a-f0-9]{64}$' -or $ConfigSha -notmatch '^[a-f0-9]{64}$'){throw 'Expected explicit lowercase SHA256 digests'}
if((Get-FileHash -Algorithm SHA256 -LiteralPath $wrapper).Hash.ToLowerInvariant() -ne $ExpectedSha){throw 'Wrapper hash changed'}
if((Get-FileHash -Algorithm SHA256 -LiteralPath $config).Hash.ToLowerInvariant() -ne $ConfigSha){throw 'Config hash changed'}
$adapter=Join-Path $here 'public_launcher_adapter.py'
$adapterSha=(Get-FileHash -Algorithm SHA256 -LiteralPath $adapter).Hash.ToLowerInvariant()
$mode=if($CompileFixture){'compile-fixture'}else{'build-local'}
$out=Join-Path $here $mode
New-Item -Type Directory -Force -Path $out|Out-Null
$src=(Get-Content -Raw -LiteralPath (Join-Path $here 'PublicLauncher.cs')).Replace('@WRAPPER_SHA@',$ExpectedSha).Replace('@CONFIG_SHA@',$ConfigSha).Replace('@ADAPTER_SHA@',$adapterSha)
if($src -notmatch 'const string Tag="v0\.28\.1";'){throw 'Public launcher tag mismatch'}
$cs=Join-Path $out 'PublicLauncher.Frozen.cs'
[System.IO.File]::WriteAllText($cs,$src,(New-Object System.Text.UTF8Encoding($false)))
$exe=Join-Path $out 'Flight-Nexus-Setup-v0.28.2.exe'
$csc=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:x64 /optimize+ /reference:System.Windows.Forms.dll /reference:Microsoft.CSharp.dll "/resource:$wrapper,wrapper" "/resource:$config,wrapper-config" "/resource:$adapter,adapter" "/out:$exe" $cs
if($LASTEXITCODE -ne 0){throw 'Public launcher compile failed'}
Get-Item -LiteralPath $exe|Select Name,Length
Get-FileHash -Algorithm SHA256 -LiteralPath $exe

