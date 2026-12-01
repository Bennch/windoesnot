# The Wild OS guest agent targets Windows .NET Framework 4.8 via Mono's mcs.
MCS = mcs -langversion:5 -target:winexe -platform:anycpu -optimize+ -warnaserror+ -r:System.ServiceProcess.dll -r:System.Core.dll -r:System.Xml.dll

.PHONY: guest check

guest:
	mkdir -p build
	$(MCS) -out:build/windoesnot-guest.exe guest/windoesnot-guest/*.cs
	python3 guest/check-api.py build/windoesnot-guest.exe guest/api.txt

check:
	PYTHONPATH=. python3 -m unittest discover -s tests -q
