# Пример PowerShell-плагина. Чтобы включить: уберите «_» в начале имени файла.
# Имя файла — фраза-команда: «пример powershell». Первая строка вывода — ответ Mike.
$free = [math]::Round((Get-PSDrive C).Free / 1GB)
Write-Output "На диске C свободно $free гигабайт."
