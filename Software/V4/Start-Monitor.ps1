# Windows PowerShell 5.1, STA, WPF. No external dependencies.
param([string]$IP='192.168.52.9',[switch]$Demo,[switch]$NoAutoConnect,[ValidateSet("Unknown","C","F")][string]$UnlabelledTemperatureUnit="Unknown",[ValidatePattern("^[A-Za-z0-9_-]+$")][string]$UnitId="Default")
$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationFramework,PresentationCore,WindowsBase
. "$PSScriptRoot\Parser.ps1"
. "$PSScriptRoot\CycleTracker.ps1"
. "$PSScriptRoot\History.ps1"
. "$PSScriptRoot\Ethernet.ps1"
[xml]$xml=Get-Content -LiteralPath "$PSScriptRoot\Dashboard.xaml" -Raw
$reader=New-Object System.Xml.XmlNodeReader $xml
$script:win=[Windows.Markup.XamlReader]::Load($reader)
$script:ui=@{}
foreach($node in $xml.SelectNodes('//*[@Name]')){$name=$node.GetAttribute('Name');$script:ui[$name]=$win.FindName($name);if(!$ui[$name]){throw "Cannot find UI element $name"}}
$ui.PortBox.Text=$IP; $ui.BaudBox.Text="52091"; $ui.UnitIP.Text=$IP
$script:connected=$false; $script:seq=0; $script:aux=@{}; $script:nextAux=[datetime]::MinValue; $script:identity=''; $script:pending=$false; $script:buffer=''; $script:lastByte=[datetime]::MinValue; $script:sentAt=[datetime]::MinValue; $script:nextPoll=[datetime]::Now; $script:tx=0; $script:rx=0; $script:miss=0; $script:lastEvent=''; $script:lastResponse=[datetime]::MinValue
$script:history=New-Object 'System.Collections.Generic.List[object]'
$script:demoMode=[bool]$Demo
$root=Join-Path $env:LOCALAPPDATA ('ETI-Dehydrator-Monitor\V2\'+$UnitId)
New-Item -ItemType Directory -Path $root -Force | Out-Null
$script:cyclePath=Join-Path $root $(if($Demo){'cycles-demo.csv'}else{'cycles.csv'})
Reset-Observation
Read-Cycles
$script:logDir=Join-Path $root ((Get-Date -Format 'yyyyMMdd_HHmmss_fff')+$(if($Demo){'_DEMO'}else{''}))
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$script:rawPath=Join-Path $logDir 'ethernet.log'; $script:csvPath=Join-Path $logDir 'telemetry.csv'; $script:eventPath=Join-Path $logDir 'events.log'
function Brush([string]$Hex){return [Windows.Media.BrushConverter]::new().ConvertFromString($Hex)}
function Set-Link([string]$Text,[string]$Color){$ui.LinkState.Text=$Text;$ui.LinkState.Foreground=Brush $Color}
function Add-Event([string]$Text){$line="$(Get-Date -Format 'HH:mm:ss')  $Text";Add-Content -LiteralPath $eventPath -Value $line -Encoding UTF8;$ui.EventLog.AppendText($line+"`r`n");$ui.EventLog.ScrollToEnd()}
function Add-Raw([string]$Text){$entry="[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff')] $Text";Add-Content -LiteralPath $rawPath -Value $entry -Encoding UTF8;$ui.RawLog.AppendText($entry+"`r`n");if($ui.RawLog.Text.Length -gt 150000){$ui.RawLog.Text=$ui.RawLog.Text.Substring($ui.RawLog.Text.Length-100000)};$ui.RawLog.ScrollToEnd()}
function State-Color([string]$State){switch($State){'IN USE'{'#4CD3A0'} 'REGENERATING'{'#F7B65B'} 'IDLE'{'#687587'} default{'#929BAA'}}}
function Display-Can([int]$Id,$Data){$c=State-Color $Data.State;$ui["Can${Id}State"].Text=$Data.State;$ui["Can${Id}State"].Foreground=Brush $c;$ui["Can${Id}Bar"].Background=Brush $c;$ui["Can${Id}Condition"].Text='Condition: '+$Data.Condition;$ui["Can${Id}Condition"].Foreground=Brush $(if($Data.Condition -in @('WET','FAILED')){'#FA7979'}else{'#929BAA'});$ui["Can${Id}Detail"].Text=if($Data.Raw){$Data.Raw}else{'No explicit canister status in reply'}}
function Show-Number($Value,[string]$Format='0.##'){if($null -eq $Value){return '--'};return ([double]$Value).ToString($Format,[Globalization.CultureInfo]::InvariantCulture)}
function Add-PlotText($Canvas,[string]$Text,[double]$X,[double]$Y){$tb=[Windows.Controls.TextBlock]::new();$tb.Text=$Text;$tb.FontSize=10;$tb.Foreground=Brush '#929BAA';[Windows.Controls.Canvas]::SetLeft($tb,$X);[Windows.Controls.Canvas]::SetTop($tb,$Y);[void]$Canvas.Children.Add($tb)}
function Draw-Line($Canvas,[double]$X1,[double]$Y1,[double]$X2,[double]$Y2,[string]$Color,[double]$Width=1){$l=[Windows.Shapes.Line]::new();$l.X1=$X1;$l.Y1=$Y1;$l.X2=$X2;$l.Y2=$Y2;$l.Stroke=Brush $Color;$l.StrokeThickness=$Width;[void]$Canvas.Children.Add($l)}
function Plot($Canvas,[string]$Key,[string]$Color,[string]$Unit){
    $Canvas.Children.Clear();$w=$Canvas.ActualWidth;$h=$Canvas.ActualHeight;if($w -lt 100 -or $h -lt 40){return};$left=48;$right=$w-12;$top=8;$bottom=$h-20
    $series=@($history | Where-Object {$null -ne $_[$Key] -and $_['Time'] -ge [datetime]::Now.AddMinutes(-30) -and $_[($Key+'Unit')] -eq $Unit})
    if(!$series.Count){Add-PlotText $Canvas 'Waiting for decoded readings' 12 30;return}
    $m=$series | ForEach-Object {[double]$_[$Key]} | Measure-Object -Minimum -Maximum;$min=[double]$m.Minimum;$max=[double]$m.Maximum
    if($max -eq $min){$pad=[Math]::Max([Math]::Abs($max)*.05,.05);$min-=$pad;$max+=$pad}
    for($i=0;$i -le 4;$i++){$y=$top+($bottom-$top)*$i/4;Draw-Line $Canvas $left $y $right $y '#30343E';Add-PlotText $Canvas (Show-Number ($max-($max-$min)*$i/4)) 0 ($y-6)}
    $end=[datetime]::Now;$start=$end.AddMinutes(-30);$prev=$null
    foreach($r in $series){$x=$left+($right-$left)*($r.Time-$start).TotalSeconds/1800;$y=$bottom-($bottom-$top)*([double]$r[$Key]-$min)/($max-$min);if($prev -and ($r.Time-$prev.Time).TotalSeconds -le 12){Draw-Line $Canvas $prev.X $prev.Y $x $y $Color 2.4};$dot=[Windows.Shapes.Ellipse]::new();$dot.Width=4;$dot.Height=4;$dot.Fill=Brush $Color;[Windows.Controls.Canvas]::SetLeft($dot,$x-2);[Windows.Controls.Canvas]::SetTop($dot,$y-2);[void]$Canvas.Children.Add($dot);$prev=@{X=$x;Y=$y;Time=$r.Time}}
    Add-PlotText $Canvas '-30 min' $left ($h-16);Add-PlotText $Canvas 'Now' ($right-23) ($h-16)
}
function Activity-Plot {
    $c=$ui.ActivityPlot;$c.Children.Clear();$w=$c.ActualWidth;if($w -lt 100){return};$left=42;$right=$w-7;$end=[datetime]::Now;$start=$end.AddMinutes(-30)
    foreach($id in 1,2){$y=($id-1)*28+4;Add-PlotText $c "CAN $id" 0 ($y+2);Draw-Line $c $left ($y+8) $right ($y+8) '#333944' 8;foreach($r in $history){if($r.Time -lt $start){continue};$x=$left+($right-$left)*($r.Time-$start).TotalSeconds/1800;$x2=[Math]::Min($right,$x+[Math]::Max(2,($right-$left)*5/1800));Draw-Line $c $x ($y+8) $x2 ($y+8) (State-Color $r["Can$id"]) 8}}
}
function Restore-History {
    $history.Clear();$cut=[datetime]::Now.AddMinutes(-30);$source=if($demoMode){'DEMO'}else{'ETHERNET'}
    foreach($f in @(Get-ChildItem -LiteralPath $root -Directory | Where-Object {$_.LastWriteTime -ge $cut} | Sort-Object Name)){
        $path=Join-Path $f.FullName 'telemetry.csv';if(!(Test-Path -LiteralPath $path) -or $path -eq $csvPath){continue}
        $lines=@(Get-Content -LiteralPath $path -TotalCount 1; Get-Content -LiteralPath $path -Tail 500)
        foreach($r in @($lines | ConvertFrom-Csv)){
            $t=[datetime]::MinValue;if(![datetime]::TryParse($r.Timestamp,[ref]$t) -or $t -lt $cut -or $r.Source -ne $source -or $r.Port -ne $ui.PortBox.Text.Trim().ToUpperInvariant()){continue}
            $row=@{Time=$t;PressureUnit=$r.PressureUnit;TemperatureUnit=$r.TemperatureUnit;DutyUnit='%';Can1=$r.Can1State;Can2=$r.Can2State}
            foreach($pair in @(@('Pressure','Pressure'),@('Temperature','Temperature'),@('Duty','DutyPercent'))){$v=0.0;$row[$pair[0]]=if([double]::TryParse([string]$r.PSObject.Properties[$pair[1]].Value,[ref]$v)){$v}else{$null}}
            $history.Add($row)
        }
    }
}
function Redraw {if($history.Count){$last=$history[$history.Count-1];Plot $ui.PressurePlot 'Pressure' '#72A9FF' $last.PressureUnit;Plot $ui.TempPlot 'Temperature' '#F7B65B' $last.TemperatureUnit;Plot $ui.DutyPlot 'Duty' '#4CD3A0' '%';Activity-Plot}}
function Handle-Reply([string]$Text,$Decoded=$null){
    if($demoMode){$script:rx++};$script:miss=0;$script:lastResponse=[datetime]::Now;Add-Raw ("Decoded status:`r`n"+$Text+"`r`nASCII HEX: "+[BitConverter]::ToString([Text.Encoding]::ASCII.GetBytes($Text)))
    $d=if($null -ne $Decoded){$Decoded}else{Decode-Status $Text}
    if($null -ne $d.Temperature){if(!$d.TemperatureUnit -and $UnlabelledTemperatureUnit -ne 'Unknown'){$d.TemperatureUnit=$UnlabelledTemperatureUnit};if($d.TemperatureUnit -eq 'F'){$d.Temperature=($d.Temperature-32)*5/9;$d.TemperatureUnit='C'}elseif($d.TemperatureUnit -ne 'C'){$d.Temperature=$null;$d.TemperatureUnit=''}}
    Display-Can 1 $d.Can1;Display-Can 2 $d.Can2;Show-Cycles $d ([datetime]::Now)
    $ui.Pressure.Text=Show-Number $d.Pressure;$ui.PressureUnit.Text=if($null -eq $d.Pressure){'Not reported'}elseif($d.PressureUnit){$d.PressureUnit}else{'Unit not reported'}
    $ui.Temperature.Text=Show-Number $d.Temperature;$ui.TemperatureUnit.Text=if($null -eq $d.Temperature){'Not reported'}elseif($d.TemperatureUnit){$d.TemperatureUnit}else{'Unit not reported'}
    $ui.Duty.Text=if($null -eq $d.Duty){'--'}else{(Show-Number $d.Duty)+'%'};$ui.Compressor.Text='Output: '+$(if($d.Compressor){$d.Compressor}else{'unknown'})
    $ui.Alarm.Text=if($d.Alarm){$d.Alarm}else{'UNKNOWN'};$ui.Alarm.Foreground=Brush $(if($d.Alarm -match '^(?:none|no alarms?|clear|normal|0)$'){'#4CD3A0'}elseif($d.Alarm){'#F7B65B'}else{'#929BAA'});$ui.Hours.Text='Run hours: '+(Show-Number $d.Hours)
    $ui.Details.Text="Identity: $(if($d.Identity){$d.Identity}else{'Not reported'})`nMode: $(if($d.Mode){$d.Mode}else{'Not reported'})`nLow pressure: $(if($d.Low){$d.Low}else{'Not reported'})`nHigh pressure: $(if($d.High){$d.High}else{'Not reported'})`nAlarm limits: $(if($d.Limits){$d.Limits}else{'Not reported'})`nAlarm details: $(if($d.AlarmDetail){$d.AlarmDetail}else{'Not reported'})`nLast reply: $(Get-Date -Format 'HH:mm:ss')"
    $row=@{Time=[datetime]::Now;Pressure=$d.Pressure;PressureUnit=$d.PressureUnit;Temperature=$d.Temperature;TemperatureUnit=$d.TemperatureUnit;Duty=$d.Duty;DutyUnit='%';Can1=$d.Can1.State;Can2=$d.Can2.State}
    $history.Add($row);while($history.Count -gt 0 -and $history[0].Time -lt [datetime]::Now.AddMinutes(-30)){$history.RemoveAt(0)}
    [pscustomobject][ordered]@{Timestamp=$row.Time.ToString('o');Port=$ui.PortBox.Text.Trim().ToUpperInvariant();Source=$(if($demoMode){'DEMO'}else{'ETHERNET'});Pressure=$d.Pressure;PressureUnit=$d.PressureUnit;Temperature=$d.Temperature;TemperatureUnit=$d.TemperatureUnit;DutyPercent=$d.Duty;Compressor=$d.Compressor;CompressorHours=$d.Hours;Can1State=$d.Can1.State;Can1Condition=$d.Can1.Condition;Can2State=$d.Can2.State;Can2Condition=$d.Can2.Condition;Alarm=$d.Alarm;Mode=$d.Mode;LowPressure=$d.Low;HighPressure=$d.High;Identity=$d.Identity;AlarmDetail=$d.AlarmDetail;AlarmLimits=$d.Limits} | Export-Csv -LiteralPath $csvPath -Append -NoTypeInformation -Encoding UTF8
    $ev="CAN1: $($d.Can1.State) / $($d.Can1.Condition) | CAN2: $($d.Can2.State) / $($d.Can2.Condition) | Alarm: $($d.Alarm)";if($ev -ne $lastEvent){Add-Event $ev;$script:lastEvent=$ev}
    $decoded=($null -ne $d.Pressure -or $null -ne $d.Temperature -or $null -ne $d.Duty -or $d.Can1.State -ne 'UNKNOWN' -or $d.Can2.State -ne 'UNKNOWN' -or $d.Alarm)
    if($demoMode){Set-Link 'DEMO / SIMULATED' '#F7B65B'}elseif($decoded){Set-Link 'LIVE / UDP' '#4CD3A0'}else{Set-Link 'RX / UNDECODED' '#F7B65B'}
    Redraw
}
function Clear-Live {
    Reset-Observation
    $ui.MarginValue.Text='NO LIVE DATA';$ui.MarginValue.Foreground=Brush '#929BAA';$ui.MarginDetail.Text='Observation interrupted; no current estimate.'
    foreach($id in 1,2){$ui["Can${id}Timing"].Text='Timing unavailable';$ui["Can${id}Estimate"].Text='Awaiting fresh data'}
    foreach($i in 1,2){Display-Can $i @{State='UNKNOWN';Condition='UNKNOWN';Raw='No current response'}}
    foreach($k in 'Pressure','Temperature','Duty'){$ui[$k].Text='--'};$ui.PressureUnit.Text='No current data';$ui.TemperatureUnit.Text='No current data';$ui.Compressor.Text='Compressor: unknown';$ui.Alarm.Text='UNKNOWN';$ui.Alarm.Foreground=Brush '#929BAA';$ui.Hours.Text='Run hours: --';$ui.Details.Text='No current data. History remains on disk.'
}
function Disconnect {
    $script:connected=$false; $script:identity='';$ui.ConnectBtn.Content='Connect';$ui.PortBox.IsEnabled=$true;Clear-Live;Set-Link 'DISCONNECTED' '#F7B65B';Add-Event 'Disconnected'
}
function Connect-Port {
    try{
        $addr=$null
        if(![Net.IPAddress]::TryParse($ui.PortBox.Text.Trim(),[ref]$addr) -or $addr.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or ($addr.GetAddressBytes())[0] -ge 224 -or ($addr.GetAddressBytes())[0] -eq 0){throw 'Enter a valid unicast IPv4 address.'}
        $ui.PortBox.Text=$addr.ToString();$ui.UnitIP.Text=$addr.ToString();$script:connected=$true;$script:identity='';$script:aux=@{};$script:nextAux=[datetime]::MinValue
        Reset-Observation;Read-Cycles;Restore-History;$ui.ConnectBtn.Content='Disconnect';$ui.PortBox.IsEnabled=$false;$script:nextPoll=[datetime]::Now;$script:miss=0;$script:lastResponse=[datetime]::MinValue
        $ui.Footer.Text="Read only | $addr / UDP 52091 | 5 sec polling";Set-Link 'CONNECTING / UDP' '#F7B65B';Add-Event "Ethernet target $addr"
    }catch{$msg=$_.Exception.Message;Disconnect;Set-Link 'NETWORK ERROR' '#FA7979';Add-Event $msg}
}
function Send-Poll {
    if(!$connected){return}
    $script:nextPoll=[datetime]::Now.AddSeconds(5)
    try{
        $m=Invoke-EtiQuery 'M';$d=Decode-EtiMetric $m
        try{$d=Merge-EtiAlarms $d (Invoke-EtiQuery 'R')}catch{Add-Raw ('R unavailable: '+$_.Exception.Message)}
        try{$q=Invoke-EtiQuery 'Q';if($q.Length -eq 4 -and $q.Substring(1) -match '^\d{3}$' -and [int][char]$q[0] -ge 64 -and [int][char]$q[0] -lt 88){$bits=[int][char]$q[0];$d.Compressor=if($bits -band 2){'Pressurizing'}else{'Not pressurizing (may be purging)'}}}catch{Add-Raw ('Q unavailable: '+$_.Exception.Message)}
        if([datetime]::Now -ge $nextAux){
            $script:nextAux=[datetime]::Now.AddSeconds(60)
            foreach($cmd in 'I','T','C'){try{$script:aux[$cmd]=Invoke-EtiQuery $cmd}catch{$script:aux.Remove($cmd);Add-Raw ("$cmd unavailable: "+$_.Exception.Message)}}
        }
        $d=Merge-EtiAux $d $aux
        Handle-Reply $m $d
    }catch{$script:miss++;Add-Raw ('Poll failed: '+$_.Exception.Message);Clear-Live;Set-Link 'NO VALID STATUS' '#FA7979';if($miss -eq 1){Add-Event 'No valid UDP status. Check IPv4 subnet, port 52091 and RX log.'}}
}
$timer=[Windows.Threading.DispatcherTimer]::new();$timer.Interval=[timespan]::FromMilliseconds(180)
$timer.Add_Tick({try{
    $now=[datetime]::Now
    if($demoMode){if($now -ge $nextPoll){$script:nextPoll=$now.AddSeconds(5);$script:tx++;$p=(0.42+0.07*[Math]::Sin($tx*.35)).ToString('0.000',[Globalization.CultureInfo]::InvariantCulture);$t=(23+2*[Math]::Sin($tx*.12)).ToString('0.0',[Globalization.CultureInfo]::InvariantCulture);$s1=if([Math]::Floor($tx/12)%2 -eq 0){'In use; Dry'}else{'Regenerating; Wet'};$s2=if($s1 -like 'In use*'){'Regenerating; Wet'}else{'In use; Dry'};Handle-Reply "DEMO ONLY`r`nPressure: $p psig`r`nTemperature: $t C`r`nDuty cycle: 4.2%`r`nCompressor: On`r`nCanister 1: $s1`r`nCanister 2: $s2`r`nAlarms: None`r`nMode: Automatic`r`nCompressor hours: 1250"}}
    elseif($connected -and $now -ge $nextPoll){Send-Poll}
    $ui.Counts.Text="TX $tx   RX $rx"
}catch{$err=$_.Exception.Message;try{Add-Event "Monitor error: $err"}catch{};try{Disconnect}catch{};Set-Link 'MONITOR ERROR' '#FA7979';if($demoMode){$timer.Stop()}}})
$ui.ConnectBtn.Add_Click({if($demoMode){return};if($connected){Disconnect}else{Connect-Port}})
$ui.PollBtn.Add_Click({try{$script:nextPoll=[datetime]::Now;if(!$demoMode){Send-Poll}}catch{Add-Event $_.Exception.Message}})
$ui.OverviewBtn.Add_Click({$ui.OverviewView.Visibility='Visible';$ui.RawView.Visibility='Collapsed';$ui.HistoryView.Visibility='Collapsed';Redraw})
$ui.RawBtn.Add_Click({$ui.RawView.Visibility='Visible';$ui.OverviewView.Visibility='Collapsed';$ui.HistoryView.Visibility='Collapsed'})
$ui.HistoryBtn.Add_Click({$ui.HistoryView.Visibility='Visible';$ui.RawView.Visibility='Collapsed';$ui.OverviewView.Visibility='Collapsed';Refresh-ArchiveSafe;Refresh-UnitArchive})
$ui.HistRefresh.Add_Click({Refresh-ArchiveSafe})
$ui.HistOpen.Add_Click({Start-Process explorer.exe -ArgumentList ('"'+$root+'"')})
$ui.UnitFetch.Add_Click({Read-UnitSnapshot})
$ui.WebBtn.Add_Click({if($demoMode){return};$addr=$null;if([Net.IPAddress]::TryParse($ui.PortBox.Text.Trim(),[ref]$addr) -and $addr.AddressFamily -eq [Net.Sockets.AddressFamily]::InterNetwork){Start-Process ('http://'+$addr.ToString()+'/')}})
$ui.HistRange.Add_SelectionChanged({if($ui.HistoryView.Visibility -eq 'Visible'){Refresh-ArchiveSafe}})
$ui.HistMetric.Add_SelectionChanged({if($ui.HistoryView.Visibility -eq 'Visible'){Refresh-ArchiveSafe}})
$ui.HistSource.Add_SelectionChanged({if($ui.HistoryView.Visibility -eq 'Visible'){Refresh-ArchiveSafe}})
$ui.UnitArchive.Add_Click({Refresh-UnitArchive})
$ui.LogsBtn.Add_Click({Start-Process explorer.exe -ArgumentList ('"'+$root+'"')})
$ui.CopyBtn.Add_Click({if($ui.RawLog.Text){[Windows.Clipboard]::SetText($ui.RawLog.Text)}})
$win.Add_SizeChanged({Redraw; if($ui.HistoryView.Visibility -eq "Visible"){Draw-ArchivePlot}})
$ui.HistPlot.Add_SizeChanged({Draw-ArchivePlot})
$win.Add_Closed({$timer.Stop();})
$win.Add_Loaded({Add-Event "Session started. Logs: $logDir";if($demoMode){Restore-History;$ui.ConnectBtn.IsEnabled=$false;$ui.PortBox.IsEnabled=$false;$ui.BaudBox.IsEnabled=$false;$ui.Footer.Text='SIMULATED DATA ONLY | No network connection';Set-Link 'DEMO / SIMULATED' '#F7B65B'}elseif(!$NoAutoConnect){Connect-Port};$timer.Start()})
[void]$win.ShowDialog()
