[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$ProjectName = "web-discovery"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ModelVolume = "${ProjectName}_ollama_models"
$ImageReference = "ollama/ollama:0.40.21"

Push-Location $ProjectRoot
try {
    docker info --format '{{.ServerVersion}}' *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Engine is not available. No resources were changed."
    }

    $ComposeArgs = @(
        "compose", "--project-directory", $ProjectRoot,
        "--project-name", $ProjectName, "--profile", "local-ai"
    )
    $CandidateContainers = @(
        docker ps -aq `
            --filter "label=com.docker.compose.project=$ProjectName" `
            --filter "label=com.docker.compose.service=ollama"
    ) | Where-Object { $_ }
    if ($LASTEXITCODE -ne 0 -or $CandidateContainers.Count -gt 1) {
        throw "Could not safely identify this project's Ollama container. No resources were changed."
    }

    $ExpectedRoot = [System.IO.Path]::GetFullPath($ProjectRoot).TrimEnd('\')
    $ExpectedComposeFile = [System.IO.Path]::GetFullPath((Join-Path $ProjectRoot "compose.yaml"))
    $TargetContainers = @()
    foreach ($ContainerId in $CandidateContainers) {
        $ContainerInfo = (docker inspect $ContainerId | ConvertFrom-Json)[0]
        if ($LASTEXITCODE -ne 0 -or -not $ContainerInfo) {
            throw "Could not inspect the candidate Ollama container. No resources were changed."
        }

        $ContainerLabels = $ContainerInfo.Config.Labels
        $LabeledRoot = [System.IO.Path]::GetFullPath(
            [string]$ContainerLabels.'com.docker.compose.project.working_dir'
        ).TrimEnd('\')
        $ComposeFiles = @(
            ([string]$ContainerLabels.'com.docker.compose.project.config_files' -split ',') |
                ForEach-Object { [System.IO.Path]::GetFullPath($_.Trim()) }
        )
        $ModelMounts = @(
            $ContainerInfo.Mounts | Where-Object {
                $_.Type -eq "volume" -and
                $_.Name -eq $ModelVolume -and
                $_.Destination -eq "/root/.ollama"
            }
        )
        if ($ContainerLabels.'com.docker.compose.project' -ne $ProjectName -or
            $ContainerLabels.'com.docker.compose.service' -ne "ollama" -or
            -not [string]::Equals($LabeledRoot, $ExpectedRoot, [System.StringComparison]::OrdinalIgnoreCase) -or
            $ExpectedComposeFile -notin $ComposeFiles -or
            $ModelMounts.Count -ne 1) {
            throw "The candidate container does not match this workspace's Compose file and model volume. No resources were changed."
        }

        $TargetContainers += $ContainerId
    }

    $VolumeInfo = $null
    docker volume inspect $ModelVolume *> $null
    if ($LASTEXITCODE -eq 0) {
        $VolumeInfo = (docker volume inspect $ModelVolume | ConvertFrom-Json)[0]
        $Labels = $VolumeInfo.Labels
        if ($Labels.'com.docker.compose.project' -ne $ProjectName -or
            $Labels.'com.docker.compose.volume' -ne "ollama_models") {
            throw "The model volume labels do not match this project. No resources were changed."
        }
        $VolumeConsumers = @(
            docker ps -aq --filter "volume=$ModelVolume"
        ) | Where-Object { $_ }
        $ExternalVolumeConsumers = @($VolumeConsumers | Where-Object { $_ -notin $TargetContainers })
        if ($ExternalVolumeConsumers.Count -gt 0) {
            throw "Another container uses $ModelVolume. No resources were changed."
        }
    }

    $ImageExists = $false
    docker image inspect $ImageReference *> $null
    if ($LASTEXITCODE -eq 0) {
        $ImageExists = $true
        $ImageConsumers = @(
            docker ps -aq --filter "ancestor=$ImageReference"
        ) | Where-Object { $_ }
        $ExternalImageConsumers = @($ImageConsumers | Where-Object { $_ -notin $TargetContainers })
    }

    Write-Host "This script can remove only this project's Ollama container, model volume, and an unshared Ollama image."
    if ($TargetContainers.Count -gt 0) { Write-Host "Ollama container: $($TargetContainers -join ', ')" }
    if ($VolumeInfo) { Write-Host "Model volume: $ModelVolume" }
    if ($ImageExists -and $ExternalImageConsumers.Count -eq 0) {
        Write-Host "Ollama image: $ImageReference"
    } elseif ($ImageExists) {
        Write-Warning "Other containers use $ImageReference; the image will be kept."
    }
    Write-Host "Protected: app_data, project files, SQLite, reports, screenshots, telemetry, and all other Docker projects."
    $Confirmation = Read-Host "Type REMOVE LOCAL AI to continue"
    if ($Confirmation -cne "REMOVE LOCAL AI") {
        Write-Host "Cancelled. No resources were changed."
        exit 0
    }

    if ($TargetContainers.Count -gt 0) {
        & docker @ComposeArgs stop ollama
        if ($LASTEXITCODE -ne 0) { throw "Could not stop this project's Ollama container." }
        & docker @ComposeArgs rm -f ollama
        if ($LASTEXITCODE -ne 0) { throw "Could not remove this project's Ollama container." }
    }

    if ($VolumeInfo) {
        $RemainingConsumers = @(
            docker ps -aq --filter "volume=$ModelVolume"
        ) | Where-Object { $_ }
        if ($RemainingConsumers.Count -gt 0) {
            Write-Warning "The model volume is still in use; it was kept."
        } else {
            docker volume rm $ModelVolume
            if ($LASTEXITCODE -ne 0) { throw "Could not remove the verified model volume." }
        }
    }

    if ($ImageExists) {
        $RemainingImageConsumers = @(
            docker ps -aq --filter "ancestor=$ImageReference"
        ) | Where-Object { $_ }
        if ($RemainingImageConsumers.Count -gt 0) {
            Write-Warning "A container still uses the image; it was kept."
        } else {
            docker image rm $ImageReference
            if ($LASTEXITCODE -ne 0) { throw "Could not remove the unshared Ollama image." }
        }
    }

    Write-Host "Local AI cleanup complete. App data and the telemetry volume were left intact."
} finally {
    Pop-Location
}
