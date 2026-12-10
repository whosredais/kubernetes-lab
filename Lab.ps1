param(
    [ValidateSet('Prepare','Start','Open','Status','Stop','CleanNamespace')]
    [string]$Action = 'Start',
    [string]$StateDir = (Join-Path $PSScriptRoot '.local'),
    [string]$MinikubePath = $env:MINIKUBE_EXE,
    [string]$KubectlPath = $env:KUBECTL_EXE,
    [int]$Port = 8088
)
$ErrorActionPreference = 'Stop'
if (-not $MinikubePath) { $MinikubePath = (Get-Command minikube -ErrorAction Stop).Source }
if (-not $KubectlPath) { $KubectlPath = (Get-Command kubectl -ErrorAction Stop).Source }
$MinikubePath = [System.IO.Path]::GetFullPath($MinikubePath)
$KubectlPath = [System.IO.Path]::GetFullPath($KubectlPath)
$env:Path = (Split-Path $KubectlPath -Parent) + [System.IO.Path]::PathSeparator + $env:Path
$StateDir = [System.IO.Path]::GetFullPath($StateDir)
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$env:MINIKUBE_HOME = Join-Path $StateDir 'minikube-home'
$env:KUBECONFIG = Join-Path $StateDir 'kubeconfig'
$profileName = 'codex-k8s-lab'
$namespaceName = 'lab-kubernetes'
function Invoke-Kubectl {
    & $KubectlPath --kubeconfig $env:KUBECONFIG --context $profileName -n $namespaceName @args
    if ($LASTEXITCODE -ne 0) { throw 'La commande kubectl a echoue.' }
}
if ($Action -in @('Prepare','Start','Open')) {
    $profileState = & $MinikubePath status -p $profileName -o json 2>$null
    $profileReady = $false
    if ($LASTEXITCODE -eq 0) {
        $statusObject = $profileState | ConvertFrom-Json
        $profileReady = $statusObject.Host -eq 'Running' -and $statusObject.APIServer -eq 'Running'
    }
    if (-not $profileReady) {
        & $MinikubePath start -p $profileName --driver=docker --cpus=2 --memory=2048 --disk-size=8g --keep-context --embed-certs --kubernetes-version=v1.37.0
        if ($LASTEXITCODE -ne 0) { throw 'Demarrage de Minikube impossible.' }
    }
    if ($Action -eq 'Prepare') { return }
    $existingDeployment = Invoke-Kubectl get deployment deployment-nginx --ignore-not-found -o name
    if (-not $existingDeployment) {
        Invoke-Kubectl apply -f (Join-Path $PSScriptRoot 'namespace.yaml')
        Invoke-Kubectl apply -f (Join-Path $PSScriptRoot 'deployment-nginx.yaml')
        Invoke-Kubectl apply -f (Join-Path $PSScriptRoot 'service-nginx.yaml')
    }
    Invoke-Kubectl rollout status deployment/deployment-nginx --timeout=180s
    Invoke-Kubectl get 'deployments,pods,services'
    if ($Action -eq 'Open') {
        Write-Host "Ouvrir http://localhost:$Port/ dans le navigateur. Ctrl+C arrete le transfert."
        Invoke-Kubectl port-forward service/service-nginx "${Port}:80" --address=127.0.0.1
    }
} elseif ($Action -eq 'Status') {
    & $MinikubePath status -p $profileName
    if ($LASTEXITCODE -eq 0) { Invoke-Kubectl get 'deployments,pods,services' }
} elseif ($Action -eq 'Stop') {
    & $MinikubePath stop -p $profileName
    if ($LASTEXITCODE -ne 0) { throw 'Arret de Minikube impossible.' }
} elseif ($Action -eq 'CleanNamespace') {
    $namespaceObject = Invoke-Kubectl get namespace $namespaceName -o json | ConvertFrom-Json
    if ($namespaceObject.metadata.labels.'app.kubernetes.io/part-of' -ne 'kubernetes-lab') {
        throw 'Le namespace ne porte pas le label du lab : nettoyage refuse.'
    }
    Invoke-Kubectl delete namespace $namespaceName --wait=true
}
