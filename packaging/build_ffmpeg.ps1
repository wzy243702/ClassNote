param(
    [Parameter(Mandatory=$true)][string]$SourceDirectory,
    [Parameter(Mandatory=$true)][string]$ToolchainDirectory,
    [string]$BuildRoot=(Join-Path (Split-Path $PSScriptRoot -Parent) 'workplace\ffmpeg-build')
)
$ErrorActionPreference='Stop'
$source=(Resolve-Path -LiteralPath $SourceDirectory).Path
$toolBin=Join-Path (Resolve-Path -LiteralPath $ToolchainDirectory).Path 'bin'
$build=[IO.Path]::GetFullPath((Join-Path $BuildRoot 'objects'))
$staging=[IO.Path]::GetFullPath((Join-Path $BuildRoot 'install'))
$buildTemp=[IO.Path]::GetFullPath((Join-Path $BuildRoot 'temp'))
New-Item -ItemType Directory -Path $build,$staging,$buildTemp -Force | Out-Null
$env:PATH=$toolBin+';'+$env:PATH
$env:LC_ALL='C'
$env:TEMP=$buildTemp
$env:TMP=$buildTemp
# Environment flags avoid leaking the developer's paths in avcodec_configuration().
$env:CFLAGS='-ffile-prefix-map='+$source.Replace('\','/')+'=./source/ffmpeg-8.0.4'
$flags=@(
    '--prefix=/classnote-ffmpeg','--target-os=mingw32','--arch=x86_64',
    '--cc=gcc','--cxx=g++','--ld=gcc','--disable-autodetect','--disable-x86asm',
    '--disable-static','--enable-shared','--disable-programs','--disable-doc',
    '--disable-debug','--disable-network','--disable-iconv','--disable-bzlib',
    '--disable-zlib','--disable-lzma','--disable-pthreads','--enable-w32threads',
    '--extra-ldflags=-static-libgcc','--disable-everything','--enable-protocol=file',
    '--enable-demuxer=aac,mov,mp3,wav,flac','--enable-parser=aac,mpegaudio,flac',
    '--enable-decoder=aac,mp3,mp3float,flac,pcm_*','--enable-filter=anull,aformat,aresample',
    '--enable-swresample','--enable-swscale','--enable-avfilter','--enable-avdevice',
    '--enable-avcodec','--enable-avformat'
)
$flags | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $BuildRoot 'configure-arguments.json') -Encoding utf8
Push-Location $build
try {
    & (Join-Path $toolBin 'sh.exe') ((Join-Path $source 'configure').Replace('\','/')) @flags
    if($LASTEXITCODE -ne 0){throw 'FFmpeg configure failed'}
    & (Join-Path $toolBin 'make.exe') -j8 V=1 'LN_S=cp -f'
    if($LASTEXITCODE -ne 0){throw 'FFmpeg build failed'}
    & (Join-Path $toolBin 'make.exe') install V=1 'LN_S=cp -f' ('DESTDIR='+$staging.Replace('\','/'))
    if($LASTEXITCODE -ne 0){throw 'FFmpeg install failed'}
} finally {Pop-Location}
Write-Output (Join-Path $staging 'classnote-ffmpeg\bin')
