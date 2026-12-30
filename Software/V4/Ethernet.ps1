# ETI ADH NETCOM manual 23526 Rev G, pp. 58-61. UDP read-only commands.
function Invoke-EtiQuery([string]$Command){
    if($Command -cnotmatch '^[MRQTIC]$'){throw 'Command not in read-only allowlist'}
    $script:seq=($seq+1)%256
    $q=[byte[]]@(0x43,$seq,[byte][char]$Command)
    $client=[Net.Sockets.UdpClient]::new()
    try{
        $client.Connect($ui.PortBox.Text.Trim(),52091);$client.Client.ReceiveTimeout=650
        $script:tx++;Add-Raw ('TX UDP '+[BitConverter]::ToString($q));[void]$client.Send($q,$q.Length)
        $remote=[Net.IPEndPoint]::new([Net.IPAddress]::Any,0);$r=$client.Receive([ref]$remote)
        Add-Raw ('RX UDP '+[BitConverter]::ToString($r))
        if($r.Length -lt 3 -or $r[1] -ne $seq -or $r[2] -ne $q[2]){throw 'Unmatched UDP reply'}
        $script:rx++
        if($r[0] -ne 0x59){throw ('Command rejected: '+[char]$r[0])}
        return [Text.Encoding]::ASCII.GetString($r,3,$r.Length-3)
    }finally{$client.Dispose()}
}
function Decode-EtiMetric([string]$Payload){
    if($Payload.Length -ne 18 -or $Payload.Substring(0,10) -notmatch '^\d{3}[+-]\d{3}\d{3}$' -or $Payload.Substring(11,7) -cnotmatch '^[NSLRAJ][NCH][OFUD][IUR][OFUD][IUR][A-]$'){throw "Unexpected M status layout: $Payload"}
    $condition=@{'O'='DRY';'F'='WET';'U'='UNKNOWN';'D'='FAILED'};$usage=@{'I'='IDLE';'U'='IN USE';'R'='REGENERATING'}
    $mode=@{'N'='Online';'S'='Standby';'L'='Leaky / not pumping';'R'='Remote';'A'='Alternating';'J'='Joint'}
    $environment=@{'N'='Normal';'C'='Cold';'H'='Hot'};$duty=[int]$Payload.Substring(7,3);if($duty -gt 100){throw 'Invalid duty cycle'}
    return @{Pressure=[int]$Payload.Substring(0,3);PressureUnit='mbar';Temperature=[int]$Payload.Substring(3,4);TemperatureUnit='C';Duty=$duty;Hours=$null;Compressor='Unknown';Mode=($mode[[string]$Payload[11]]+' / environment '+$environment[[string]$Payload[12]]+' / system code '+$Payload[10]);Alarm=$(if($Payload[17] -eq 'A'){'ACTIVE (codes unavailable)'}else{'None'});AlarmDetail='Code query unavailable';Low=$null;High=$null;Limits=$null;Identity=$null;Can1=@{State=$usage[[string]$Payload[14]];Condition=$condition[[string]$Payload[13]];Raw=('Controller code '+$Payload.Substring(13,2))};Can2=@{State=$usage[[string]$Payload[16]];Condition=$condition[[string]$Payload[15]];Raw=('Controller code '+$Payload.Substring(15,2))}}
}
function Merge-EtiAlarms($d,[AllowEmptyString()][string]$Payload){
    $labels=@('Low pressure','High pressure','High duty cycle','High temperature','Low temperature','Unused','Can 1 heating failure','Can 1 cooling failure','Can 2 heating failure','Can 2 cooling failure','Unable to pressurize','Dew point alarm','Unused','Communication error','Can 1 thermistor','Can 2 thermistor','Ambient thermistor','Overpressure','Calibration memory error','Pressure limits memory error','Short cycling','Pump shutdown')
    if($Payload -cnotmatch '^(\d{2})*$'){return $d}
    $codes=@();$detail=@()
    for($i=0;$i -lt $Payload.Length;$i+=2){$n=[int]$Payload.Substring($i,2);$prefix=if($n -in 3,4,5,6,13,14){'W'}else{'A'};$code="$prefix$n";$codes+=$code;$label=if($n -ge 1 -and $n -le $labels.Count){$labels[$n-1]}else{'Unknown code'};$detail+="$code $label"}
    if($codes.Count){$d.Alarm=$codes -join ', ';$d.AlarmDetail=$detail -join '; '}
    elseif($d.Alarm -eq 'None'){$d.AlarmDetail='No active codes'}else{$d.AlarmDetail='M and R differ; alarm remains active'}
    return $d
}
function Merge-EtiAux($d,$a){
    if($a.ContainsKey('T') -and $a['T'] -match '^\d+(\.\d+)?$'){$d.Hours=[double]::Parse($a['T'],[Globalization.CultureInfo]::InvariantCulture)}
    if($a.ContainsKey('I') -and $a['I'] -match '^[^;]+;[^;]+$'){$d.Identity=$a['I']}
    if($a.ContainsKey('C') -and $a['C'] -cmatch '^[EeMm]\d{12}$'){
        $c=$a['C'];$factor=if($c[0] -in 'E','e'){0.01}else{1};$unit=if($factor -eq 1){'mbar'}else{'psi'}
        $v=@(for($i=1;$i -lt 13;$i+=3){([int]$c.Substring($i,3))*$factor});$d.Low="$($v[1]) $unit";$d.High="$($v[2]) $unit";$d.Limits="Low $($v[0]) / high $($v[3]) $unit"
    }
    return $d
}
