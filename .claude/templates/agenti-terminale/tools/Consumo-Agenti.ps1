<#
.SYNOPSIS
  Consumo di token di TUTTE le radici dei due agenti da terminale, in un colpo.

.DESCRIPTION
  Il problema che risolve e' banale e costoso: il consumo di un piano si guarda
  una radice alla volta, e con sei radici su due agenti nessuno lo fa mai. Il
  risultato e' che si lavora su una flotta satura mentre un'altra e' ferma, che
  e' precisamente lo spreco che il setup multi-account esiste per evitare.

  Legge i contatori locali tramite una versione fissata di ccusage, senza
  inviare sessioni o contatori altrove. Il primo avvio di npx, se manca la versione fissata, scarica
  il programma; --offline evita il recupero dei prezzi. Prima di costruire
  strumentazione si guarda che cosa il sistema produce da solo.

  ATTENZIONE alla lettura del risultato, perche' e' il punto in cui si sbaglia:
  la colonna in valuta e' NOZIONALE, cioe' quanto quei token costerebbero a
  tariffa a consumo. Su un piano in abbonamento non si paga: serve come
  indicatore di valore, non come spesa. Le colonne che contano sono quelle dei
  token, e fra queste `Cache Read` e' contesto riletto, non lavoro nuovo.

.PARAMETER Giorni
  Finestra in giorni. Default 1, cioe' oggi.

.PARAMETER Dettaglio
  Mostra anche i JSON completi letti in precedenza, uno per radice, senza nuove richieste.

.PARAMETER Json
  Emette il riepilogo come JSON, per usarlo da un altro strumento.

.EXAMPLE
  .\scripts\Consumo-Agenti.ps1
.EXAMPLE
  .\scripts\Consumo-Agenti.ps1 -Giorni 7
.EXAMPLE
  .\scripts\Consumo-Agenti.ps1 -Json

.NOTES
  Scheda: docs\10_CODEX_CLI_E_WORKSPACE_OPENAI.md
  Richiede Node (per `npx ccusage`). Nessuna installazione permanente.
#>
[CmdletBinding()]
param(
  [int]$Giorni = 1,
  [switch]$Dettaglio,
  [switch]$Json
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# In modalita JSON l'uscita e' letta da un programma come UTF-8: Windows PowerShell 5.1 scrive
# con la codifica della console, e un messaggio d'errore con un carattere fuori da ASCII rendeva
# il JSON illeggibile (prova test_schema_sconosciuto_non_diventa_consumo_zero, 2026-12-21).
if ($Json) { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false }

function Trova($prefisso) {
  @(Get-ChildItem -LiteralPath $env:USERPROFILE -Directory -Filter "$prefisso*" -ErrorAction SilentlyContinue |
    Sort-Object Name)
}

$radici = @()
foreach ($d in (Trova '.claude-account')) { $radici += [pscustomobject]@{ Agente = 'Claude'; Nome = $d.Name; Percorso = $d.FullName } }
foreach ($d in (Trova '.codex-account')) { $radici += [pscustomobject]@{ Agente = 'Codex'; Nome = $d.Name; Percorso = $d.FullName } }

# Le radici di default dei due agenti: non hanno numero ma consumano quota, e
# dimenticarle e' il modo piu' facile di non capire dove sono finiti i token.
foreach ($coppia in @(@('Claude', '.claude'), @('Codex', '.codex'))) {
  $p = Join-Path $env:USERPROFILE $coppia[1]
  if (Test-Path -LiteralPath $p) {
    $radici += [pscustomobject]@{ Agente = $coppia[0]; Nome = $coppia[1] + ' (default)'; Percorso = $p }
  }
}

if ($radici.Count -eq 0) {
  Write-Host 'Nessuna radice di agente trovata nel profilo utente.' -ForegroundColor Yellow
  exit 1
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Write-Host 'Node non disponibile: ccusage non puo essere eseguito.' -ForegroundColor Red
  exit 1
}

$da = (Get-Date).AddDays(-([Math]::Max($Giorni, 1) - 1)).ToString('yyyyMMdd')
$pacchettoCcusage = 'ccusage@20.1.3'

if (-not $Json) {
  Write-Host ''
  Write-Host ("=== Consumo agenti, dal {0} ({1} giorni) ===" -f $da, $Giorni) -ForegroundColor Cyan
  Write-Host ''
}

$righe = @()
$rapporti = @()
$erroriConsumo = 0
foreach ($r in $radici) {
  # Il sottocomando sceglie la sola flotta: non servono radici vuote fittizie.
  $vecchioClaude = $env:CLAUDE_CONFIG_DIR
  $vecchioCodex = $env:CODEX_HOME
  if ($r.Agente -eq 'Claude') { $env:CLAUDE_CONFIG_DIR = $r.Percorso; $sorgente = 'claude' }
  else { $env:CODEX_HOME = $r.Percorso; $sorgente = 'codex' }

  $totale = $null
  $statoConsumo = 'errore'
  $erroreConsumo = $null
  try {
    $argomentiCcusage = @('--yes', $pacchettoCcusage, $sorgente, 'daily', '--since', $da, '--json', '--offline')
    if ($sorgente -eq 'codex') { $argomentiCcusage += '--no-cost' }
    $out = & 'npx' @argomentiCcusage 2>$null | Out-String
    if ($LASTEXITCODE -ne 0) { throw ('ccusage ha restituito codice {0}' -f $LASTEXITCODE) }
    $j = $out | ConvertFrom-Json -ErrorAction Stop
    if ($null -eq $j -or $j.PSObject.Properties.Name -notcontains 'daily' -or $j.daily -isnot [array]) {
      throw 'Report ccusage non conforme: manca la lista daily'
    }
    $misurato = [int64]0
    foreach ($g in $j.daily) {
      foreach ($campo in @('inputTokens', 'outputTokens', 'cacheCreationTokens', 'cacheReadTokens')) {
        if ($null -eq $g -or $g.PSObject.Properties.Name -notcontains $campo) { throw ('Contatore assente: {0}' -f $campo) }
        $valore = $g.$campo
        if (($valore -isnot [int] -and $valore -isnot [long]) -or $valore -lt 0) {
          throw ('Contatore non valido: {0}' -f $campo)
        }
        $misurato += [int64]$valore
      }
    }
    $totale = $misurato
    $statoConsumo = 'misurato'
    $rapporti += [pscustomobject]@{ Radice = $r.Nome; Report = $j }
  }
  catch { $erroriConsumo++; $erroreConsumo = $_.Exception.Message }
  finally {
    $env:CLAUDE_CONFIG_DIR = $vecchioClaude
    $env:CODEX_HOME = $vecchioCodex
  }

  $righe += [pscustomobject]@{
    Agente = $r.Agente
    Radice = $r.Nome
    Token  = $totale
    Stato  = $statoConsumo
    Errore = $erroreConsumo
  }
}

if ($Json) {
  ConvertTo-Json -InputObject @($righe) -Depth 3
  if ($erroriConsumo) { exit 1 }
  exit 0
}

$righe | Format-Table Agente, Radice, Token, Stato -AutoSize
foreach ($r in @($righe | Where-Object { $_.Stato -eq 'errore' })) {
  Write-Host ('{0}: {1}' -f $r.Radice, $r.Errore) -ForegroundColor Yellow
}

$perAgente = @($righe | Where-Object { $_.Token -gt 0 } | Group-Object Agente |
  ForEach-Object { [pscustomobject]@{ Agente = $_.Name; Token = ($_.Group | Measure-Object Token -Sum).Sum } })

if ($perAgente) {
  Write-Host 'Per flotta:' -ForegroundColor Cyan
  $perAgente | Format-Table -AutoSize
  if ($perAgente.Count -ge 2) {
    $max = ($perAgente | Sort-Object Token -Descending)[0]
    $min = ($perAgente | Sort-Object Token)[0]
    if ($min.Token -gt 0 -and $max.Token / [double]$min.Token -gt 5) {
      Write-Host ("Squilibrio: {0} consuma {1:N0}x rispetto a {2}." -f $max.Agente, ($max.Token / [double]$min.Token), $min.Agente) -ForegroundColor Yellow
      Write-Host 'Il serbatoio fermo e la leva che aumenta il lavoro svolto senza avvicinare un limite.' -ForegroundColor Yellow
    }
  }
}

Write-Host ''
Write-Host 'Nota di lettura: la valuta in ccusage e NOZIONALE, non e una spesa su un' -ForegroundColor DarkGray
Write-Host 'piano in abbonamento. Cache Read e contesto riletto, non lavoro nuovo.' -ForegroundColor DarkGray
if ($Dettaglio) {
  foreach ($rapporto in $rapporti) {
    Write-Host ('=== rapporto gia letto: {0} ===' -f $rapporto.Radice) -ForegroundColor Cyan
    $rapporto.Report | ConvertTo-Json -Depth 20
  }
}
Write-Host ''
if ($erroriConsumo) { exit 1 }
exit 0
