Set objFSO = CreateObject("Scripting.FileSystemObject")
Set objShell = CreateObject("WScript.Shell")
strRoot = objFSO.GetParentFolderName(WScript.ScriptFullName)
strMain = objFSO.BuildPath(strRoot, "pet_app\main.py")
strCmd = """pythonw.exe"" """ & strMain & """"
objShell.Run strCmd, 0, False
