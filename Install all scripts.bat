@echo off
rem Installs MayaTools into <Documents>\maya\scripts\MayaTools and maya_YEAR\prefs\shelves into every
rem <Documents>\maya\<year>\prefs\shelves (no other prefs; Maya may stay open). See Install.bat /allscripts.
call "%~dp0Install.bat" /allscripts %*
