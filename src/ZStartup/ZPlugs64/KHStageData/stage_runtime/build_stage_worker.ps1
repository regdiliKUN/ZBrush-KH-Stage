$ErrorActionPreference = 'Stop'
$stageRuntime = $PSScriptRoot
$stageCompiler = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$stageSource = Join-Path $stageRuntime 'StageWorker.cs'
$stageBinary = Join-Path $stageRuntime 'StageWorker.exe'
& $stageCompiler /nologo /target:winexe /platform:x64 /optimize+ /debug- /reference:System.Web.Extensions.dll "/out:$stageBinary" $stageSource
if ($LASTEXITCODE -ne 0) { throw "C# compilation failed with exit code $LASTEXITCODE" }
Get-FileHash -LiteralPath $stageBinary -Algorithm SHA256
