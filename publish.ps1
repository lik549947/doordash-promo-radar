param([ValidateSet('upload', 'deploy')][string]$Mode = 'upload')

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    git fetch origin main
    if ($LASTEXITCODE) { throw 'Unable to fetch main.' }
    $main = git rev-parse origin/main
    if ((git rev-parse HEAD) -ne $main -or (git status --porcelain --untracked-files=normal)) {
        throw 'Use a clean checkout of origin/main.'
    }
    python build.py
    if ($LASTEXITCODE) { throw 'Build rejected. Deployment stopped.' }
    if ($Mode -eq 'upload') {
        wrangler.cmd versions upload --message "origin/main $main"
    } else {
        wrangler.cmd deploy --message "origin/main $main"
    }
    if ($LASTEXITCODE) { throw 'Worker version command failed.' }
} finally {
    Pop-Location
}
