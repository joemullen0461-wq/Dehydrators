# Conservative label-based decoder. No assumed fixed offsets in terminal mode.
function Find-Field([string]$Text,[string]$Pattern) {
    $m=[regex]::Match($Text,$Pattern,[System.Text.RegularExpressions.RegexOptions]::IgnoreCase -bor [System.Text.RegularExpressions.RegexOptions]::Multiline)
    if($m.Success){ return $m.Groups[1].Value.Trim() }; return $null
}
function Find-Number([string]$Text,[string]$Pattern) {
    $v=Find-Field $Text $Pattern
    if($null -eq $v){return $null}
    $n=0.0
    if([double]::TryParse($v,[Globalization.NumberStyles]::Float,[Globalization.CultureInfo]::InvariantCulture,[ref]$n)){return $n}; return $null
}
function Read-Canister([string]$Text,[int]$Id){
    $prefix='\b(?:canister|cannister|tower|bed|can)\s*(?:no\.?\s*|#\s*)?'+$(if($Id -eq 1){'(?:1|one)'}else{'(?:2|two)'})+'\b'
    $lines=@([regex]::Matches($Text,'(?im)'+$prefix+'[^\r\n]*') | ForEach-Object { $_.Value })
    $s=$lines -join ' | '
    # If the report puts both canisters on one line, isolate each section.
    $other=if($Id -eq 1){'(?:2|two)'}else{'(?:1|one)'}
    $s=[regex]::Split($s,'(?i)\b(?:canister|cannister|tower|bed|can)\s*(?:no\.?\s*|#\s*)?'+$other+'\b')[0]
    $state='UNKNOWN'; $condition='UNKNOWN'
    if($s -match '(?i)\b(?:not\s+(?:in use|online|regenerating)|off[- ]?line)\b'){$state='IDLE'}
    elseif($s -match '(?i)\b(?:regenerat(?:ing|ion|e)|reg|heating|purging|cooling)\b' -and $s -notmatch '(?i)\bregeneration\s*(?:count|hours|time|complete|cycles)\b'){$state='REGENERATING'}
    elseif($s -match '(?i)\b(?:in[- ]?use|use|online|on[- ]line|active|drying|pressurizing|selected)\b'){$state='IN USE'}
    elseif($s -match '(?i)\b(?:idle|idl|standby|not in use|off)\b'){$state='IDLE'}
    if($s -match '(?i)\b(?:failed|failure|bad|dead|ded)\b'){$condition='FAILED'}
    elseif($s -match '(?i)\b(?:wet|full)\b'){$condition='WET'}
    elseif($s -match '(?i)\b(?:dry|ready|rdy)\b'){$condition='DRY'}
    elseif($s -match '(?i)\b(?:suspect|questionable|ini|init|initial)\b'){$condition='SUSPECT'}
    if($state -eq 'UNKNOWN'){
        if($Text -match ('(?im)^\s*(?:active|online|in.use|selected)\s+canister\s*[:=]?\s*'+$Id+'\b')){$state='IN USE'}
        elseif($Text -match ('(?im)^\s*(?:regenerating|regeneration)\s+canister\s*[:=]?\s*'+$Id+'\b')){$state='REGENERATING'}
    }
    return @{State=$state;Condition=$condition;Raw=$s}
}
function Decode-Status([string]$Text){
    $Text=$Text -replace '\r\n|\r',"`n"
    $n='([-+]?\d+(?:\.\d+)?)'; $sep='[ \t]*[:=]?[ \t]*'
    $p='(?im)^\s*(?:(?:system|current|output|actual|line)\s+)?(?:pressure|P)\b'+$sep+$n+'\s*(psig|psi|mbar|millibars?|kpa|hpa|bar|in\s*H2O)?'
    $t='(?im)^\s*(?:(?:ambient|system|internal|case|air)\s+)?(?:temperature|temp|T)\b'+$sep+$n+'[ \t]*(?:deg(?:rees?)?\.?[ \t]*|\u00b0[ \t]*)?([CF])?'
    $pm=[regex]::Match($Text,$p); $tm=[regex]::Match($Text,$t)
    $pu=''; $tu=''; if($pm.Success){$pu=$pm.Groups[2].Value}; if($tm.Success){$tu=$tm.Groups[2].Value}
    return @{
        Pressure=(Find-Number $Text $p); PressureUnit=$pu; Temperature=(Find-Number $Text $t); TemperatureUnit=$tu
        Duty=(Find-Number $Text ('(?im)^\s*(?:compressor\s+)?(?:duty\s*cycle|duty|DC)\b'+$sep+$n))
        Hours=(Find-Number $Text ('(?im)^\s*(?:compressor\s+(?:run\s*)?hours|(?:compressor\s+)?run\s*(?:time|hours)|operating\s+hours)\b'+$sep+$n))
        Compressor=(Find-Field $Text '(?im)^\s*compressor(?:\s+(?:status|state))?\s*[:=]?\s*(on|off|running|stopped|idle)\b')
        Alarm=(Find-Field $Text '(?im)^\s*(?:active\s+)?alarms?(?:\s+(?:status|state))?\s*[:=]?\s*([^\r\n]+)')
        Mode=(Find-Field $Text '(?im)^\s*(?:system\s+)?(?:mode|system\s+status)\s*[:=]?\s*([^\r\n]+)')
        Low=(Find-Field $Text '(?im)^\s*(?:low|start|cut.in)\s+pressure(?:\s+(?:setpoint|limit))?\s*[:=]?\s*([^\r\n]+)')
        High=(Find-Field $Text '(?im)^\s*(?:high|stop|cut.out)\s+pressure(?:\s+(?:setpoint|limit))?\s*[:=]?\s*([^\r\n]+)')
        Can1=(Read-Canister $Text 1); Can2=(Read-Canister $Text 2)
    }
}
