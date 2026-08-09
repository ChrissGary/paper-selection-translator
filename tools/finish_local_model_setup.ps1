param(
    [string]$ModelName = "qwen3:14b",
    [string]$ModelDirectory = $env:OLLAMA_MODELS,
    [string]$OllamaExecutable = $env:OLLAMA_EXECUTABLE
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($ModelDirectory)) {
    $ModelDirectory = Join-Path $HOME ".ollama\models"
}
$ModelDirectory = [System.IO.Path]::GetFullPath($ModelDirectory)
$logPath = Join-Path $ModelDirectory "setup.log"
$completionMarker = Join-Path $ModelDirectory "SETUP_COMPLETE.txt"
$errorMarker = Join-Path $ModelDirectory "SETUP_ERROR.txt"
$pullStdout = Join-Path $ModelDirectory "ollama-pull.stdout.log"
$pullStderr = Join-Path $ModelDirectory "ollama-pull.stderr.log"

New-Item -ItemType Directory -Path $ModelDirectory -Force | Out-Null
Remove-Item -LiteralPath $errorMarker -Force -ErrorAction SilentlyContinue

function Write-SetupLog {
    param([string]$Message)
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $Message"
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
}

function Find-OllamaExecutable {
    if ($OllamaExecutable -and (Test-Path -LiteralPath $OllamaExecutable -PathType Leaf)) {
        return [System.IO.Path]::GetFullPath($OllamaExecutable)
    }

    $command = Get-Command "ollama" -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    $candidates = @()
    if ($env:LOCALAPPDATA) {
        $candidates += Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    }
    if ($env:ProgramFiles) {
        $candidates += Join-Path $env:ProgramFiles "Ollama\ollama.exe"
    }
    return $candidates |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
}

try {
    $ollama = Find-OllamaExecutable
    if (-not $ollama) {
        throw "Ollama was not found. Install Ollama or set OLLAMA_EXECUTABLE to ollama.exe."
    }

    [Environment]::SetEnvironmentVariable("OLLAMA_MODELS", $ModelDirectory, "User")
    [Environment]::SetEnvironmentVariable("OLLAMA_EXECUTABLE", $ollama, "User")
    $env:OLLAMA_MODELS = $ModelDirectory
    $env:OLLAMA_EXECUTABLE = $ollama
    Write-SetupLog "Using Ollama at $ollama."
    Write-SetupLog "Using model directory $ModelDirectory."

    $serverReady = $false
    for ($attempt = 0; $attempt -lt 3 -and -not $serverReady; $attempt++) {
        try {
            Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 | Out-Null
            $serverReady = $true
        } catch {
            if ($attempt -eq 0) {
                Start-Process -FilePath $ollama -ArgumentList "serve" `
                    -WorkingDirectory (Split-Path -Parent $ollama) -WindowStyle Hidden
            }
            Start-Sleep -Seconds 4
        }
    }
    if (-not $serverReady) {
        throw "The Ollama service did not start."
    }

    Write-SetupLog "Pulling $ModelName."
    $pull = Start-Process -FilePath $ollama -ArgumentList @("pull", $ModelName) `
        -WorkingDirectory (Split-Path -Parent $ollama) -WindowStyle Hidden -PassThru -Wait `
        -RedirectStandardOutput $pullStdout -RedirectStandardError $pullStderr
    if ($pull.ExitCode -ne 0) {
        $pullError = Get-Content -LiteralPath $pullStderr -Raw -ErrorAction SilentlyContinue
        if ($pullError) {
            Write-SetupLog "Ollama pull output: $pullError"
        }
        throw "Model download exited with code $($pull.ExitCode)."
    }

    $modelList = (& $ollama list | Out-String)
    if ($modelList -notmatch [regex]::Escape($ModelName)) {
        throw "$ModelName is not present after download."
    }

    Write-SetupLog "Running the structured academic sentence test."
    $schema = @{
        type = "object"
        properties = @{
            translation = @{ type = "string" }
            main_clause = @{ type = "string" }
            clause_layers = @{ type = "array"; items = @{ type = "string" } }
            logic = @{ type = "string" }
            reading_order = @{ type = "string" }
            key_terms = @{ type = "array"; items = @{ type = "string" } }
        }
        required = @(
            "translation",
            "main_clause",
            "clause_layers",
            "logic",
            "reading_order",
            "key_terms"
        )
    }
    $testSentence = "Although the intervention was associated with improved outcomes, whether this association reflects a causal effect remains uncertain because residual confounding cannot be excluded."
    $requestBody = @{
        model = $ModelName
        stream = $false
        think = $false
        keep_alive = "10m"
        format = $schema
        options = @{ temperature = 0; num_ctx = 4096 }
        messages = @(
            @{
                role = "system"
                content = "Act as a scientific English reading tutor. Respond in Simplified Chinese. Translate faithfully and analyze the main clause, clause hierarchy, logic, reading order, and key terms. Preserve epistemic strength and never turn association into causation. Return only an object matching the JSON schema."
            },
            @{ role = "user"; content = $testSentence }
        )
    } | ConvertTo-Json -Depth 12
    $testResponse = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:11434/api/chat" `
        -ContentType "application/json; charset=utf-8" `
        -Body ([Text.Encoding]::UTF8.GetBytes($requestBody)) `
        -TimeoutSec 240
    $testResult = $testResponse.message.content | ConvertFrom-Json
    if (-not $testResult.translation -or -not $testResult.main_clause -or -not $testResult.reading_order) {
        throw "The local model test returned incomplete structured analysis."
    }

    $testResult | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (
        Join-Path $ModelDirectory "MODEL_TEST_RESULT.json"
    ) -Encoding UTF8
    Set-Content -LiteralPath $completionMarker -Value (
        "Completed $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')`r`nModel: $ModelName`r`nLocation: $ModelDirectory"
    ) -Encoding UTF8
    Remove-Item -LiteralPath $pullStdout, $pullStderr -Force -ErrorAction SilentlyContinue
    Write-SetupLog "Local model setup completed successfully."
} catch {
    Write-SetupLog "ERROR: $($_.Exception.Message)"
    Set-Content -LiteralPath $errorMarker -Value $_.Exception.ToString() -Encoding UTF8
    exit 1
}
