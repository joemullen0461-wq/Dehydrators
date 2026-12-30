$ErrorActionPreference='Stop'
. "$PSScriptRoot\Ethernet.ps1"
$d=Decode-EtiMetric '035+024012-NNOUFR-'
if($d.Pressure -ne 35 -or $d.Temperature -ne 24 -or $d.Duty -ne 12 -or $d.Can1.State -ne 'IN USE' -or $d.Can1.Condition -ne 'DRY' -or $d.Can2.State -ne 'REGENERATING' -or $d.Can2.Condition -ne 'WET'){throw 'Metric fixture failed'}
$d=Merge-EtiAlarms $d '0712'
if($d.Alarm -ne 'A7, A12'){throw 'Alarm fixture failed'}
$d=Merge-EtiAux $d @{'I'='NETCOM;123';'T'='1234.5';'C'='M010020030040'}
if($d.Hours -ne 1234.5 -or $d.Low -ne '20 mbar' -or $d.High -ne '30 mbar'){throw 'Aux fixture failed'}
$bad=$false;try{Decode-EtiMetric 'bad' | Out-Null}catch{$bad=$true};if(!$bad){throw 'Invalid status not rejected'}
Write-Host 'Decoder fixture checks passed' -ForegroundColor Green
