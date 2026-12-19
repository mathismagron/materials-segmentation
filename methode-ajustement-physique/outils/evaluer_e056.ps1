# Depuis le dossier de la methode, rejouer les quatre controles E056 du Medium.
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$Poids = 'runs/E055/moyen-g55/meilleur.pt',
    [string]$Prefixe = 'runs/E056/medium',
    [ValidateSet('labels_2', 'labels_3', 'geometrique')]
    [string]$Verite = 'labels_2'
)

$ErrorActionPreference = 'Stop'
$py = '.\.venv\Scripts\python.exe'
if (-not $env:MATERIALS_SEG_DATA) { throw 'Definir MATERIALS_SEG_DATA avant le lancement.' }
$base = Join-Path $env:MATERIALS_SEG_DATA 'derived\mesures'
$scenes = @(Get-ChildItem "$base\synthetic-cluster" -Directory -Filter '*_d8_6000' |
    Sort-Object Name | Select-Object -ExpandProperty FullName)
$moka = Join-Path $base 'moka_pot_d8_50000'
if ($scenes.Count -eq 0) { throw "Aucune table Blender dans $base\synthetic-cluster" }
foreach ($fichier in @($py, $Poids, "$moka\debut.npy", 'matseg\partition_ouverte.py')) {
    if (-not (Test-Path -LiteralPath $fichier -PathType Leaf)) { throw "Fichier $fichier introuvable" }
}
Write-Output "$($scenes.Count) scenes Blender et une cafetiere MARTINE"
foreach ($n in 6000, 20000) {
    $tables = @($moka)
    $dossier = "$Prefixe-moka-20k"
    if ($n -eq 6000) {
        $tables = $scenes + $moka
        $dossier = $Prefixe
    }
    foreach ($hybride in $false, $true) {
        $dest = $dossier
        $options = @()
        if ($hybride) {
            $dest += '-hybride'
            $options += '--controle-pics'
        }
        if (-not $PSCmdlet.ShouldProcess($dest, "Segmenter et noter $($tables.Count) objet(s) a $n points")) {
            continue
        }
        if (Test-Path -LiteralPath $dest) {
            throw "Dossier existant $dest. Choisir un autre -Prefixe pour conserver les resultats."
        }
        & $py -u -m matseg.partition_ouverte @tables --poids $Poids --points $n @options --sortie $dest
        if ($LASTEXITCODE -ne 0) { throw "Echec de la segmentation dans $dest" }
        & $py -u -m matseg.noter_ouverte --predictions $dest --poids $Poids --verite $Verite > "$dest/notation.log"
        if ($LASTEXITCODE -ne 0) { throw "Echec de la notation dans $dest" }
        Write-Output "Resultats dans $dest/scores.json"
    }
}
