$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
Add-Type -AssemblyName System.Speech
New-Item -Force -ItemType Directory outputs | Out-Null
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voice.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet, [System.Speech.Synthesis.VoiceAge]::NotSet, 0, [cultureinfo]'zh-CN')
    if ($voice.Voice.Culture.Name -ne 'zh-CN') { throw '需要先安装中文离线语音包。' }
    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 16, 1)
    $voice.SetOutputToWaveFile((Join-Path $PWD 'outputs/speech.wav'), $format)
    $voice.Speak('先不要提交代码，请检查这个插件的语音输入功能。')
    $voice.SetOutputToNull()
    $voice.SetOutputToWaveFile((Join-Path $PWD 'outputs/terms.wav'), $format)
    $voice.Speak('我想给派安装一个扩展，先不要改配置。')
} finally {
    $voice.Dispose()
}
& .venv\Scripts\python.exe -X utf8 -m test.speech
if ($LASTEXITCODE) { throw '离线转写检查失败。' }
