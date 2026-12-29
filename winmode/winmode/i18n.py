"""User-facing Windows mode text. Stored service messages stay in English."""

import os
from pathlib import Path
import pwd
import re
import string

SETTINGS = Path.home() / ".config/quickshell/default/settings.txt"
_cache = None
_RUNTIME_TEMPLATES = frozenset((
    "About {minutes} minutes left",
    "Windows mode needs {need} free and this PC has {free}.",
    "Windows mode needs: {packages}.",
    "Microsoft didn't allow the download from here. ({error})",
    "Microsoft's download page didn't answer as expected. ({error})",
    "The download stopped. ({error})",
    "Windows stopped getting ready at {step}. Try again.",
    "Windows stopped partway through getting ready. Try again, and if it happens again, send it with Report a problem so we can put it right. Stalled at: {step}",
    "Windows didn't activate. Microsoft's answer was 0x{code}; check the key, or try again later.",
    "The Windows desktop couldn't open. ({error})",
    "Windows mode couldn't open {name}. ({error})",
    "Windows mode on this PC is set up for {name}.",
    "Asking Microsoft for {version}",
    "That file couldn't be checked. ({error})",
    "The software TPM is not installed ({tool}). Install the swtpm package, then try again.",
    "The software TPM cannot start ({tool}): {reason}. Windows mode needs it. Update the system in Settings > Updates, then try again.",
    "{label}: {received} of {total}",
    "Windows doesn't list an uninstaller for {name}. Open the Windows desktop from Windows mode in Settings and remove it in Windows' own Settings.",
    "{name} couldn't be uninstalled. Try again.",
))


def lang():
    """Read the desktop setting on each call; reread contents only after a change."""
    global _cache
    try:
        stat = SETTINGS.stat()
        stamp = (str(SETTINGS), stat.st_mtime_ns, stat.st_size)
        if _cache is None or _cache[0] != stamp:
            value = None
            for line in SETTINGS.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip().startswith("uiLanguage="):
                    value = line.split("=", 1)[1].strip().lower()
            _cache = (stamp, None if not value else "de" if value.startswith("de") else "en")
        if _cache[1]:
            return _cache[1]
    except OSError:
        _cache = None
    for key in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(key, "").split(":", 1)[0].lower()
        if value and value not in ("c", "posix"):
            return "de" if value.startswith("de") else "en"
    return "en"


DE = {
    "Drivers": "Treiber",
    "{label}: {received} of {total}": "{label}: {received} von {total}",
    "Windows stopped partway through installing. Try again, and if it happens again, send it with Report a problem so we can put it right.": "Windows hat die Installation nicht abgeschlossen. Versuche es erneut. Wenn es wieder passiert, sende einen Problembericht.",
    "Windows Setup loaded, then stopped before it installed anything. Try again, and if it happens again, report the problem. Check windows-screen.png in Windows mode's state folder for where it stopped.": "Die Windows-Einrichtung wurde geladen, hat aber nichts installiert. Versuche es erneut und melde das Problem, falls es wieder passiert. Prüfe windows-screen.png im Zustandsordner des Windows-Modus, um zu sehen, wo es stehen blieb.",
    "Windows Setup loaded from your file, then stopped before it installed anything. Start over and let Windows mode download Windows from Microsoft instead.": "Die Windows-Einrichtung aus deiner Datei wurde geladen, hat aber nichts installiert. Beginne von vorn und lasse den Windows-Modus Windows von Microsoft herunterladen.",
    "Windows stopped getting ready at {step}. Try again.": "Windows hat die Vorbereitung bei {step} abgebrochen. Versuche es erneut.",
    "Windows stopped partway through getting ready. Try again, and if it happens again, send it with Report a problem so we can put it right. Stalled at: {step}": "Windows hat die Vorbereitung bei {step} nicht fortgesetzt. Versuche es erneut und sende einen Problembericht, falls es wieder passiert.",
    "One of Windows' setup steps was taking far too long, so setup skipped it and carried on.": "Ein Schritt der Windows-Einrichtung dauerte zu lange. Die Einrichtung hat ihn übersprungen und fortgesetzt.",
    "The software TPM is not installed ({tool}). Install the swtpm package, then try again.": "Der Software-TPM ist nicht installiert ({tool}). Installiere das Paket swtpm und versuche es erneut.",
    "The software TPM cannot start ({tool}): {reason}. Windows mode needs it. Update the system in Settings > Updates, then try again.": "Der Software-TPM startet nicht ({tool}): {reason}. Der Windows-Modus braucht ihn. Aktualisiere das System unter Einstellungen > Updates und versuche es erneut.",
    "That's more memory than this PC can spare.": "Das ist mehr Arbeitsspeicher, als dieser Rechner entbehren kann.",
    "Windows mode couldn't change its memory. Try again.": "Der Windows-Modus konnte den Arbeitsspeicher nicht ändern. Versuche es erneut.",
    "Installing drivers for the virtual machine": "Treiber für die virtuelle Maschine werden installiert",
    "Connecting your shared folders": "Deine freigegebenen Ordner werden verbunden",
    "Installing the WinDoesNot helper": "Der WinDoesNot-Helfer wird installiert",
    "Turning on the window connection": "Die Fensterverbindung wird eingeschaltet",
    "Setting up your Windows account": "Dein Windows-Konto wird eingerichtet",
    "Removing adverts, tracking and unneeded apps": "Werbung, Tracking und unnötige Apps werden entfernt",
    "Setting up updates": "Updates werden eingerichtet",
    "Linking Documents, Pictures and Downloads": "Dokumente, Bilder und Downloads werden verknüpft",
    "Preparing Office": "Office wird vorbereitet",
    "Making startup faster": "Der Start wird beschleunigt",
    "Installing graphics support": "Grafikunterstützung wird installiert",
    "Installing runtimes (Visual C++, .NET)": "Laufzeitbibliotheken werden installiert (Visual C++, .NET)",
    "Matching your colours": "Deine Farben werden übernommen",
    "Finishing": "Wird abgeschlossen",
    "Camera and microphone will be available the next time Windows mode starts.": "Kamera und Mikrofon sind ab dem nächsten Start des Windows-Modus verfügbar.",
    "Windows mode": "Windows-Modus",
    "Windows desktop": "Windows-Desktop",
    "Activate Windows": "Windows aktivieren",
    "This isn't available yet.": "Das ist noch nicht verfügbar.",
    "Windows mode is being removed.": "Der Windows-Modus wird entfernt.",
    "Windows is open for activation. Finish in the Windows desktop, or press Cancel in Settings, then try again.": "Windows ist für die Aktivierung geöffnet. Schließe sie im Windows-Desktop ab oder wähle in den Einstellungen Abbrechen und versuche es erneut.",
    "Windows is starting up from off, which takes a minute or two and only happens now and then. {name} will open as soon as it's ready.": "Windows startet neu. Das dauert ein bis zwei Minuten und passiert nur gelegentlich. {name} öffnet sich, sobald es bereit ist.",
    "Windows mode is being brought back from where it was saved. {name} will open as soon as it's ready.": "Der Windows-Modus wird aus dem gespeicherten Zustand geladen. {name} öffnet sich, sobald er bereit ist.",
    "Windows setup had a problem.": "Bei der Windows-Einrichtung ist ein Problem aufgetreten.",
    "Windows mode lost its connection to Windows.": "Der Windows-Modus hat die Verbindung zu Windows verloren.",
    "Windows mode couldn't sign in to Windows.": "Der Windows-Modus konnte sich nicht bei Windows anmelden.",
    "Windows mode couldn't reconnect to Windows.": "Der Windows-Modus konnte die Verbindung zu Windows nicht wiederherstellen.",
    "Windows mode couldn't start.": "Der Windows-Modus konnte nicht starten.",
    "Windows mode couldn't start. Try again, or restart the PC.": "Der Windows-Modus konnte nicht starten. Versuche es erneut oder starte den PC neu.",
    "That Windows app didn't open.": "Die Windows-App konnte nicht geöffnet werden.",
    "That Windows app didn't open. Try again.": "Die Windows-App konnte nicht geöffnet werden. Versuche es erneut.",
    "Windows mode's background service didn't answer.": "Der Hintergrunddienst des Windows-Modus antwortet nicht.",
    "Windows mode's background service didn't answer. Restart the PC, then try again.": "Der Hintergrunddienst des Windows-Modus antwortet nicht. Starte den PC neu und versuche es erneut.",
    "Windows mode couldn't sign in to Windows. Restart the PC, then try again.": "Der Windows-Modus konnte sich nicht bei Windows anmelden. Starte den PC neu und versuche es erneut.",
    "The Windows desktop couldn't open. ({error})": "Der Windows-Desktop konnte nicht geöffnet werden. ({error})",
    "Windows mode couldn't open {name}. ({error})": "Der Windows-Modus konnte {name} nicht öffnen. ({error})",
    "That Windows app isn't installed any more.": "Diese Windows-App ist nicht mehr installiert.",
    "Windows apps can only open files in your shared folders. Move it to Documents, then try again.": "Windows-Apps können nur Dateien aus deinen freigegebenen Ordnern öffnen. Verschiebe die Datei nach Dokumente und versuche es erneut.",
    "Windows apps can only open files in your shared folders. Copy {names} into Documents and open the copy?": "Windows-Apps können nur Dateien aus deinen freigegebenen Ordnern öffnen. {names} nach Dokumente kopieren und die Kopie öffnen?",
    "The file couldn't be copied to Documents. Check there's space on this PC.": "Die Datei konnte nicht nach Dokumente kopiert werden. Prüfe, ob auf diesem PC genug Platz ist.",
    "Windows mode isn't answering. Restart the PC, then try again.": "Der Windows-Modus antwortet nicht. Starte den PC neu und versuche es erneut.",
    "That file isn't there any more.": "Die Datei ist nicht mehr vorhanden.",
    "The installer couldn't be copied. Check there's space on this PC.": "Das Installationsprogramm konnte nicht kopiert werden. Prüfe den freien Speicherplatz auf diesem PC.",
    "Windows didn't allow the installation.": "Windows hat die Installation nicht zugelassen.",
    "Installation failed. Check your internet connection and try again.": "Die Installation ist fehlgeschlagen. Prüfe die Internetverbindung und versuche es noch einmal.",
    "Windows is already set up. To delete it, use “Remove Windows mode”.": "Windows ist bereits eingerichtet. Zum Löschen nutze „Windows-Modus entfernen“.",
    "Windows mode couldn't list its apps. Try again when Windows mode is running.": "Der Windows-Modus konnte seine Apps nicht auflisten. Versuche es erneut, sobald er läuft.",
    "That request couldn't be read.": "Die Anfrage konnte nicht gelesen werden.",
    "A web browser couldn't be opened.": "Der Webbrowser konnte nicht geöffnet werden.",
    "That isn't something Windows mode can do.": "Das kann der Windows-Modus nicht tun.",
    "Windows couldn't be paused.": "Windows konnte nicht pausiert werden.",
    "Windows couldn't be saved to disk.": "Windows konnte nicht auf dem Datenträger gespeichert werden.",
    "Windows mode is busy. Try again in a moment.": "Der Windows-Modus ist beschäftigt. Versuche es gleich noch einmal.",
    "This PC's processor can't run current versions of Windows 11, so Windows mode won't work on it.": "Der Prozessor dieses PCs kann aktuelle Versionen von Windows 11 nicht ausführen. Deshalb funktioniert der Windows-Modus hier nicht.",
    "This file is a changed copy of Windows with setup answers of its own, which stop Windows mode setting it up. Use an original from Microsoft.": "Diese veränderte Windows-Kopie enthält eigene Antworten für die Einrichtung und verhindert damit die Einrichtung des Windows-Modus. Verwende ein Original von Microsoft.",
    "The PC stopped without warning while Windows was being installed more than once. Setup is waiting for you. Try again, or start over.": "Der PC ist während der Windows-Installation wiederholt unerwartet ausgegangen. Die Einrichtung wartet auf dich. Versuche es erneut oder beginne von vorn.",
    "Windows couldn't be resumed.": "Windows konnte nicht fortgesetzt werden.",
    "Windows couldn't start.": "Windows konnte nicht starten.",
    "Windows couldn't restart.": "Windows konnte nicht neu starten.",
    "Windows couldn't shut down.": "Windows konnte nicht herunterfahren.",
    "That didn't work. Try again, or restart the PC.": "Das hat nicht geklappt. Versuche es erneut oder starte den PC neu.",
    "Windows didn't finish shutting down, so Windows mode switched it off.": "Windows fuhr nicht vollständig herunter. Der Windows-Modus hat es ausgeschaltet.",
    "Windows mode couldn't keep your Windows apps, so WinDoesNot didn't {action}. Save your work in them, then try again.": "Der Windows-Modus konnte deine Windows-Apps nicht sichern. Deshalb wurde WinDoesNot nicht {action}. Speichere deine Arbeit darin und versuche es erneut.",
    "Setting up Windows mode": "Windows-Modus wird eingerichtet",
    "Carry on using WinDoesNot. {what} will be ready {when}. Follow along from Windows mode on the taskbar.": "Du kannst WinDoesNot weiter benutzen. {what} sind {when} bereit. Den Fortschritt siehst du im Windows-Modus auf der Taskleiste.",
    "Word, Excel, PowerPoint and Outlook": "Word, Excel, PowerPoint und Outlook",
    "Windows apps": "Windows-Apps",
    "Show progress": "Fortschritt anzeigen",
    "in about a minute": "in etwa einer Minute",
    "in about {minutes} minutes": "in etwa {minutes} Minuten",
    "soon": "bald",
    "OK": "OK",
    "Windows mode is ready": "Der Windows-Modus ist bereit",
    "{apps} and {last}": "{apps} und {last}",
    "{apps} is in Start. Open it and sign in once with your Microsoft account.": "{apps} ist im Startmenü. Öffne die App und melde dich einmal mit deinem Microsoft-Konto an.",
    "{apps} are in Start. Open one and sign in once with your Microsoft account.": "{apps} sind im Startmenü. Öffne eine App und melde dich einmal mit deinem Microsoft-Konto an.",
    "Windows apps you install appear in Start.": "Installierte Windows-Apps erscheinen im Startmenü.",
    "Show in Start": "Im Startmenü anzeigen",
    "Open Word": "Word öffnen",
    "Unknown app or invalid internet setting.": "Unbekannte App oder ungültige Interneteinstellung.",
    "That setting couldn't be changed.": "Die Einstellung konnte nicht geändert werden.",
    "Choose ask, always, or never for camera and microphone.": "Wähle für Kamera und Mikrofon Fragen, Immer oder Nie.",
    "That folder can't be shared with Windows.": "Dieser Ordner kann nicht für Windows freigegeben werden.",
    "Windows mode couldn't save that. Try again.": "Der Windows-Modus konnte das nicht speichern. Versuche es erneut.",
    "That setting isn't available.": "Diese Einstellung ist nicht verfügbar.",
    "Only an administrator can give devices to Windows.": "Nur Administratoren können Geräte an Windows übergeben.",
    "That device isn't plugged in any more.": "Dieses Gerät ist nicht mehr angeschlossen.",
    "WinDoesNot needs this device, so it can't go to Windows.": "WinDoesNot braucht dieses Gerät. Es kann nicht an Windows übergeben werden.",
    "USB protection is blocking this device. Allow it first.": "Der USB-Schutz blockiert dieses Gerät. Erlaube es zuerst.",
    "Windows already has as many devices as it can take. Switch one off first.": "Windows hat bereits die maximale Zahl an Geräten. Trenne zuerst eines.",
    "Windows couldn't take this device. Unplug it, plug it back in and try again.": "Windows konnte das Gerät nicht übernehmen. Ziehe es ab, stecke es wieder ein und versuche es erneut.",
    "Windows mode couldn't tell who is asking.": "Der Windows-Modus konnte nicht feststellen, wer die Anfrage stellt.",
    "Windows mode on this PC is set up for {name}.": "Der Windows-Modus auf diesem PC ist für {name} eingerichtet.",
    "About a minute left": "Noch etwa eine Minute",
    "About {minutes} minutes left": "Noch etwa {minutes} Minuten",
    "Waiting for the internet. Setup carries on by itself as soon as you're back online.": "Warte auf Internet. Die Einrichtung läuft automatisch weiter, sobald du wieder online bist.",
    "Setup hit a problem and is trying that step again.": "Bei der Einrichtung ist ein Problem aufgetreten. Der Schritt wird erneut versucht.",
    "Setup hit the same problem twice, so it's going back a step and doing that again.": "Dasselbe Problem ist zweimal aufgetreten. Die Einrichtung geht einen Schritt zurück und versucht es erneut.",
    "Windows mode needs {need} free and this PC has {free}.": "Der Windows-Modus braucht {need} freien Speicherplatz. Auf diesem PC sind {free} frei.",
    "Windows mode needs: {packages}.": "Der Windows-Modus benötigt: {packages}.",
    "Microsoft didn't allow the download from here. ({error})": "Microsoft hat den Download von hier nicht zugelassen. ({error})",
    "Microsoft's download page didn't answer as expected. ({error})": "Microsofts Downloadseite hat unerwartet geantwortet. ({error})",
    "The download stopped. ({error})": "Der Download wurde unterbrochen. ({error})",
    "The Windows download didn't match Microsoft's signature twice, so it was deleted.": "Die Windows-Datei stimmte zweimal nicht mit Microsofts Signatur überein und wurde gelöscht.",
    "The driver download moved somewhere unexpected.": "Der Treiber-Download wurde unerwartet umgeleitet.",
    "The drivers download came back as something other than the drivers. Try again in a while.": "Der Treiber-Download enthielt nicht die erwarteten Treiber. Versuche es später erneut.",
    "Windows didn't finish installing. Try again, and if it happens twice, restart the PC first.": "Die Windows-Installation wurde nicht abgeschlossen. Versuche es erneut. Wenn es wieder passiert, starte zuerst den PC neu.",
    "Windows switched itself off while installing. Try again.": "Windows hat sich während der Installation ausgeschaltet. Versuche es erneut.",
    "Windows Setup didn't start. Try again, and if it happens twice, restart the PC first.": "Die Windows-Einrichtung startete nicht. Versuche es erneut. Wenn es wieder passiert, starte zuerst den PC neu.",
    "Windows didn't start. Try again, and if it happens twice, restart the PC first.": "Windows startete nicht. Versuche es erneut. Wenn es wieder passiert, starte zuerst den PC neu.",
    "Windows didn't finish getting ready. Try again.": "Windows wurde nicht vollständig vorbereitet. Versuche es erneut.",
    "Windows couldn't finish getting ready. Try again.": "Windows konnte die Vorbereitung nicht abschließen. Versuche es erneut.",
    "Microsoft 365 couldn't be downloaded. Add it later from Settings.": "Microsoft 365 konnte nicht heruntergeladen werden. Füge es später in den Einstellungen hinzu.",
    "Microsoft 365 didn't finish installing. Add it later from Settings.": "Die Installation von Microsoft 365 wurde nicht abgeschlossen. Füge es später in den Einstellungen hinzu.",
    "Microsoft 365 didn't install. Add it later from Settings.": "Microsoft 365 wurde nicht installiert. Füge es später in den Einstellungen hinzu.",
    "This PC's licence couldn't be read. Go back and add a product key instead.": "Die Lizenz dieses PCs konnte nicht gelesen werden. Geh zurück und gib stattdessen einen Produktschlüssel ein.",
    "The product key couldn't be read. Start over and type it again.": "Der Produktschlüssel konnte nicht gelesen werden. Beginne von vorn und gib ihn erneut ein.",
    "Your Windows 11 file couldn't be read. Check the drive it's on is connected, then try again.": "Deine Windows-11-Datei konnte nicht gelesen werden. Prüfe, ob der Datenträger angeschlossen ist, und versuche es erneut.",
    "The download kept stopping, although this PC is online. The server may be busy.": "Der Download wurde wiederholt unterbrochen, obwohl dieser PC online ist. Der Server könnte überlastet sein.",
    "This licence is for Windows 11 Home, which can't show Windows apps on WinDoesNot.": "Diese Lizenz gilt für Windows 11 Home. Damit können Windows-Apps nicht auf WinDoesNot angezeigt werden.",
    "Windows mode couldn't finish setting up. Try again, and if it happens twice, restart the PC first.": "Der Windows-Modus konnte die Einrichtung nicht abschließen. Versuche es erneut. Wenn es wieder passiert, starte zuerst den PC neu.",
    "That file couldn't be found.": "Die Datei wurde nicht gefunden.",
    "Your Windows 11 file couldn't be checked. Try again.": "Deine Windows-11-Datei konnte nicht geprüft werden. Versuche es erneut.",
    "That file couldn't be checked. ({error})": "Die Datei konnte nicht geprüft werden. ({error})",
    "Getting the drivers Windows needs": "Benötigte Windows-Treiber werden geladen",
    "Asking Microsoft for {version}": "{version} wird bei Microsoft angefragt",
    "Checking the Windows image": "Windows-Abbild wird geprüft",
    "Checking it's Windows 11 Pro": "Windows-11-Pro-Version wird geprüft",
    "Checking it against Microsoft's signature": "Wird mit Microsofts Signatur abgeglichen",
    "Copying Windows 11 from your file": "Windows 11 wird aus deiner Datei kopiert",
    "Windows didn't accept that key. It may be for Home, which Windows mode can't use. Windows works without activating; add a Windows 11 Pro key any time in Settings.": "Windows hat diesen Schlüssel nicht akzeptiert. Er könnte für Home gelten, das der Windows-Modus nicht verwenden kann. Windows funktioniert auch ohne Aktivierung. Du kannst jederzeit in den Einstellungen einen Windows-11-Pro-Schlüssel hinzufügen.",
    "This PC's licence is for another edition of Windows, usually Home, which Windows mode can't use. Windows works without activating; add a Windows 11 Pro key any time in Settings.": "Die Lizenz dieses PCs gilt für eine andere Windows-Ausgabe, meist Home. Der Windows-Modus kann sie nicht verwenden. Windows funktioniert auch ohne Aktivierung. Du kannst jederzeit in den Einstellungen einen Windows-11-Pro-Schlüssel hinzufügen.",
    "Microsoft says this key is already in use on another PC, or on an earlier Windows mode. Microsoft may let you move it: open the Windows desktop, then Settings, Activation, and choose Troubleshoot.": "Laut Microsoft wird dieser Schlüssel bereits auf einem anderen PC oder in einem früheren Windows-Modus verwendet. Möglicherweise kannst du ihn übertragen: Öffne im Windows-Desktop Einstellungen, Aktivierung und dann Problembehandlung.",
    "Windows is already activated.": "Windows ist bereits aktiviert.",
    "Windows mode couldn't add the account for activating.": "Der Windows-Modus konnte das Konto für die Aktivierung nicht hinzufügen.",
    "Windows mode couldn't add the account for activating. Try again, or restart the PC.": "Der Windows-Modus konnte das Konto für die Aktivierung nicht hinzufügen. Versuche es erneut oder starte den PC neu.",
    "Windows isn't running, so the account for activating is removed the next time it starts.": "Windows läuft nicht. Das Aktivierungskonto wird beim nächsten Start entfernt.",
    "Windows mode couldn't remove the account for activating yet. It tries again by itself.": "Der Windows-Modus konnte das Aktivierungskonto noch nicht entfernen. Er versucht es automatisch erneut.",
    "Windows doesn't list an uninstaller for {name}. Open the Windows desktop from Windows mode in Settings and remove it in Windows' own Settings.": "Windows führt kein Deinstallationsprogramm für {name} auf. Öffne den Windows-Desktop über den Windows-Modus in den Einstellungen und entferne die App dort.",
    "{name} couldn't be uninstalled. Try again.": "{name} konnte nicht deinstalliert werden. Versuche es erneut.",
    "Windows mode couldn't ask about unsaved work, so Windows was saved to disk with everything still open. Start Windows mode to continue.": "Der Windows-Modus konnte nicht nach ungespeicherter Arbeit fragen. Windows wurde mit allen offenen Apps auf dem Datenträger gespeichert. Starte den Windows-Modus, um fortzufahren.",
    "Windows mode's background service didn't answer. It removes the extra account by itself when it next starts.": "Der Hintergrunddienst des Windows-Modus antwortet nicht. Beim nächsten Start entfernt er das zusätzliche Konto automatisch.",
    "Not activated yet. Windows works without activating; add a Windows 11 Pro key any time in Settings.": "Noch nicht aktiviert. Windows funktioniert auch ohne Aktivierung. Du kannst jederzeit in den Einstellungen einen Windows-11-Pro-Schlüssel hinzufügen.",
    "Windows works without activating; add a Windows 11 Pro key any time in Settings.": "Windows funktioniert auch ohne Aktivierung. Du kannst jederzeit in den Einstellungen einen Windows-11-Pro-Schlüssel hinzufügen.",
    "Copy Windows 11 from your file": "Windows 11 aus deiner Datei kopieren",
    "Download Windows 11 from Microsoft": "Windows 11 von Microsoft herunterladen",
    "Install Windows": "Windows installieren",
    "Activate with your product key": "Mit deinem Produktschlüssel aktivieren",
    "Activation": "Aktivierung",
    "Activate with this PC's licence": "Mit der Lizenz dieses PCs aktivieren",
    "Tune for speed and privacy": "Geschwindigkeit und Datenschutz optimieren",
    "Install Microsoft 365": "Microsoft 365 installieren",
    "Checked that it's Windows 11 Pro": "Als Windows 11 Pro geprüft",
    "About 6 GB, checked against Microsoft's signature": "Etwa 6 GB, anhand von Microsofts Signatur geprüft",
    "Automatic, no questions to answer": "Automatisch, ohne Rückfragen",
    "Skipped, as you chose. Add a key any time in Settings.": "Wie gewünscht übersprungen. Du kannst jederzeit in den Einstellungen einen Schlüssel hinzufügen.",
    "Removes adverts, tracking and apps you won't use": "Entfernt Werbung, Tracking und unnötige Apps",
    "Word, Excel, PowerPoint, Outlook, OneNote": "Word, Excel, PowerPoint, Outlook, OneNote",
    "The last setup is still stopping. Try again in a minute.": "Die letzte Einrichtung wird noch beendet. Versuche es in einer Minute erneut.",
    "Windows mode is already being set up.": "Der Windows-Modus wird bereits eingerichtet.",
    "Windows mode is set up on this PC already.": "Der Windows-Modus ist auf diesem PC bereits eingerichtet.",
    "Accept Microsoft's licence terms first.": "Akzeptiere zuerst Microsofts Lizenzbedingungen.",
    "That licence choice isn't one Windows mode knows.": "Diese Lizenzauswahl kennt der Windows-Modus nicht.",
    "That doesn't look like a Windows product key. Check it and try again.": "Das sieht nicht wie ein Windows-Produktschlüssel aus. Prüfe ihn und versuche es erneut.",
    "That isn't a Windows 11 ISO.": "Das ist kein Windows-11-ISO.",
    "That file isn't a Windows 11 ISO from Microsoft, so it wasn't used.": "Die Datei ist kein Windows-11-ISO von Microsoft und wurde deshalb nicht verwendet.",
    "This PC has no Windows licence built in.": "Dieser PC hat keine integrierte Windows-Lizenz.",
    "Open a Windows app first, so Windows is running, then try again.": "Öffne zuerst eine Windows-App, damit Windows läuft, und versuche es dann erneut.",
    "Windows didn't accept that key. Check it, and that it's for Windows 11 Pro: Windows mode can't use a Home key.": "Windows hat den Schlüssel nicht akzeptiert. Prüfe ihn und ob er für Windows 11 Pro gilt. Ein Home-Schlüssel funktioniert hier nicht.",
    "Windows didn't take that key. Check it, and that this PC is online, then try again.": "Windows hat den Schlüssel nicht übernommen. Prüfe ihn und die Internetverbindung und versuche es erneut.",
    "The key is in, but Windows couldn't reach Microsoft to activate. It tries again by itself when it's online.": "Der Schlüssel ist eingegeben, aber Windows konnte Microsoft zur Aktivierung nicht erreichen. Sobald es online ist, versucht es das erneut.",
    "Microsoft won't activate with this key. It may be blocked or not genuine. Check where it came from.": "Microsoft aktiviert diesen Schlüssel nicht. Er könnte gesperrt oder ungültig sein. Prüfe seine Herkunft.",
    "This is a volume licence key that activates through an organisation's own server, which Windows mode can't reach.": "Dieser Volumenlizenzschlüssel wird über einen Server deiner Organisation aktiviert, den der Windows-Modus nicht erreichen kann.",
    "Microsoft found no licence for this PC with this key. Check the key is for Windows 11 Pro.": "Microsoft hat mit diesem Schlüssel keine Lizenz für diesen PC gefunden. Prüfe, ob er für Windows 11 Pro gilt.",
    "Windows didn't activate. Microsoft's answer was 0x{code}; check the key, or try again later.": "Windows wurde nicht aktiviert. Microsoft meldete 0x{code}. Prüfe den Schlüssel oder versuche es später erneut.",
    "This PC's licence is for another edition of Windows, usually Home, which Windows mode can't use.": "Die Lizenz dieses PCs gilt für eine andere Windows-Ausgabe, meist Home. Der Windows-Modus kann sie nicht verwenden.",
    "Microsoft says this key is for another edition of Windows, usually Home. Windows mode runs Windows 11 Pro, so it needs a Windows 11 Pro key.": "Laut Microsoft gilt dieser Schlüssel für eine andere Windows-Ausgabe, meist Home. Der Windows-Modus braucht einen Schlüssel für Windows 11 Pro.",
}


def t(text, **kw):
    return (DE.get(text, text) if lang() == "de" else text).format(**kw)


def localize(text, language=None):
    """Translate an already formatted service message without altering storage."""
    if not isinstance(text, str) or (language or lang()) != "de":
        return text
    leave = re.fullmatch(r"Windows mode couldn't keep your Windows apps, so WinDoesNot didn't (restart|sign out|shut down)\. Save your work in them, then try again\.", text)
    if leave:
        action = {"restart": "neu gestartet", "sign out": "abgemeldet", "shut down": "heruntergefahren"}[leave[1]]
        return DE["Windows mode couldn't keep your Windows apps, so WinDoesNot didn't {action}. Save your work in them, then try again."].format(action=action)
    if text in DE:
        return DE[text]
    suffix = " Windows works without activating; add a Windows 11 Pro key any time in Settings."
    if text.endswith(suffix):
        return localize(text[:-len(suffix)].rstrip()) + " " + DE[suffix.strip()]
    for source in _RUNTIME_TEMPLATES:
        target = DE[source]
        fields = []
        parts = []
        for literal, field, _, _ in string.Formatter().parse(source):
            parts.append(re.escape(literal))
            if field:
                if field in fields:
                    parts.append(f"(?P={field})")
                else:
                    fields.append(field)
                    parts.append(f"(?P<{field}>.+?)")
        match = re.fullmatch("".join(parts), text, flags=re.DOTALL)
        if match:
            # German sizes take a decimal comma: 43,0 GB
            values = {k: re.sub(r"^(\d+)\.(\d+) (GB|MB)$", r"\1,\2 \3", v) for k, v in match.groupdict().items()}
            if "label" in values:
                values["label"] = DE.get(values["label"], values["label"])
            return target.format(**values)
    return text


def localize_for_uid(text, uid):
    """For a root service replying to a particular desktop user."""
    if uid is None or uid == 0:
        return text
    try:
        settings = Path(pwd.getpwuid(uid).pw_dir) / ".config/quickshell/default/settings.txt"
        for line in settings.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("uiLanguage="):
                value = line.split("=", 1)[1].strip().lower()
                if value:
                    return localize(text, "de" if value.startswith("de") else "en")
    except (OSError, KeyError):
        pass
    return localize(text)


_DISPLAY_FIELDS = frozenset(("title", "detail", "text", "left", "notice", "problem", "failed", "message", "error"))


def localize_fields(value, key=""):
    """Translate display fields in a status/result, leaving IDs and diagnostics intact."""
    if isinstance(value, dict):
        return {name: localize_fields(item, name) for name, item in value.items()}
    if isinstance(value, list):
        return [localize_fields(item, key) for item in value]
    return localize(value) if key in _DISPLAY_FIELDS and isinstance(value, str) else value
