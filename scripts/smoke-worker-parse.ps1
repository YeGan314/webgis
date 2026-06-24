$ErrorActionPreference = "Stop"

$base = "http://127.0.0.1:8000/api"
$code = "API-WORKER-CSV-" + [guid]::NewGuid().ToString("N").Substring(0, 8)
$tmp = Join-Path $env:TEMP "$code.csv"

Set-Content -Path $tmp -Encoding utf8 -Value "name,category,value`nA,road,12`nB,river,5"

$resourceBody = @{
  resource_code = $code
  name = "worker-csv-test"
  resource_type = "table"
  summary = "temporary worker parse test"
  keywords = @("worker", "csv")
} | ConvertTo-Json -Depth 10

$resource = Invoke-RestMethod -Method Post -Uri "$base/resources" -ContentType "application/json; charset=utf-8" -Body $resourceBody
$uploadJson = curl.exe -s -X POST -F "upload=@$tmp;type=text/csv" "http://127.0.0.1:8000/api/resources/$($resource.id)/files"
$file = $uploadJson | ConvertFrom-Json
$task = Invoke-RestMethod -Method Post -Uri "$base/resources/$($resource.id)/files/$($file.id)/parse"

$done = $false
$fileAfter = $null
for ($i = 1; $i -le 20; $i++) {
  Start-Sleep -Seconds 2
  $files = Invoke-RestMethod -Uri "$base/resources/$($resource.id)/files"
  $fileAfter = $files | Where-Object { $_.id -eq $file.id } | Select-Object -First 1
  if ($fileAfter.parse_status -eq "success") {
    $done = $true
    break
  }
  if ($fileAfter.parse_status -eq "failed") {
    break
  }
}

$fields = Invoke-RestMethod -Uri "$base/resources/$($resource.id)/fields"

$summary = [ordered]@{
  resource_id = $resource.id
  file_id = $file.id
  task_id = $task.id
  parse_done = $done
  parse_status = $fileAfter.parse_status
  field_count = $fields.Count
  fields = @($fields | ForEach-Object { $_.field_name })
}

$summary | ConvertTo-Json -Depth 10

docker exec webgis-postgis psql -U webgis -d webgis -c "DELETE FROM app.data_resources WHERE resource_code = '$code'; DELETE FROM ops.tasks WHERE resource_id IS NULL AND task_type = 'parse_file';" | Out-Null
Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
