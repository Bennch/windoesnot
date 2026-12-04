// SPDX-License-Identifier: GPL-3.0-or-later
#include "AppSelectionWidget.h"
#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QLineEdit>
#include <QFile>
#include <QTemporaryDir>
#include <QTimer>
#include <QMessageBox>
#include <QAbstractButton>
#include <iostream>
int main(int argc,char** argv) {
    QApplication app(argc,argv);
    if(argc<2)return 1;
    AppSelectionWidget widget(QString::fromLocal8Bit(argv[1]));
    widget.resize(760,620);widget.show();app.processEvents();
    auto require=[](bool condition,const char* message){if(!condition){std::cerr<<message<<"\n";std::exit(2);}};
    require(widget.selectedIds().contains("libreoffice"),"recommended selection missing");
    widget.applyProfile("minimal");require(widget.selectedIds()==QStringList({"archives", "firefox", "loupe"}),"minimal profile wrong");
    widget.applyProfile("gaming");require(widget.selectedIds().contains("steam"),"gaming profile wrong");
    auto* search=widget.findChild<QLineEdit*>("appSearch");search->setText("gimp");app.processEvents();
    require(widget.findChild<QCheckBox*>("app-gimp")->isVisible(),"matching search hidden");
    require(!widget.findChild<QCheckBox*>("app-steam")->isVisible(),"nonmatching search visible");
    require(widget.selectedIds().contains("steam"),"filter erased selection");search->clear();
    auto* firefox = widget.findChild<QCheckBox*>("app-firefox");
    require(firefox->isEnabled(),"system app inaccessible");
    QTimer::singleShot(0, [] { auto* dialog = qobject_cast<QMessageBox*>(QApplication::activeModalWidget()); if (dialog) dialog->button(QMessageBox::No)->click(); });
    firefox->click(); require(firefox->isChecked(), "cancel did not restore selection");
    QTimer::singleShot(0, [] { auto* dialog = qobject_cast<QMessageBox*>(QApplication::activeModalWidget()); if (dialog) dialog->button(QMessageBox::Yes)->click(); });
    firefox->click(); require(!widget.selectedIds().contains("firefox"), "confirmed deselection lost");
    widget.applyProfile("minimal"); require(!widget.selectedIds().contains("firefox"), "profile restored deselected system app");
    QString error;const auto before=widget.selectedIds();require(!widget.setSelection({"arbitrary-package"},&error),"unknown selection accepted");require(widget.selectedIds()==before,"invalid import changed selection");
    QTemporaryDir temp;QString path=temp.filePath("my profile.json");require(widget.exportProfile(path,&error),"export failed");widget.applyProfile("minimal");require(widget.importProfile(path,&error),"import failed");require(widget.selectedIds()==before,"roundtrip lost selection");
    QFile bad(temp.filePath("bad.json"));require(bad.open(QIODevice::WriteOnly),"cannot write invalid fixture");bad.write("{\"schema_version\":1,\"selected\":[\"firefox\"],\"command\":\"ignored\"}");bad.close();require(!widget.importProfile(bad.fileName(),&error),"unknown profile field accepted");
    widget.setGerman(true);widget.applyProfile("recommended");app.processEvents();
    const auto selectedBeforeTheme = widget.selectedIds();
    widget.setDarkMode(false); app.processEvents();
    require(widget.styleSheet().contains("#f2f2f2"),"light appearance missing");
    require(widget.selectedIds()==selectedBeforeTheme,"appearance switch erased selection");
    if(argc>2)widget.grab().save(QString::fromLocal8Bit(argv[2])+".light.png");
    widget.setDarkMode(true); app.processEvents();
    require(widget.styleSheet().contains("#202020"),"dark appearance missing");

    // "What gets installed?": components appear only when all their packages are on the system; the selection is listed by category.
    widget.applyProfile("recommended");
    const QString withAll = widget.installOverviewHtml({"hyprland 1","windoesnot-desktop 1","windoesnot-quickshell 1","windoesnot-plugins 1","swaync 1","hyprlock 1","hypridle 1","bluez 1","windoesnot-bluetooth 1"}, true);
    require(withAll.contains("Desktop mit Taskleiste"),"desktop component missing from overview");
    require(withAll.contains("Bluetooth"),"bluetooth component missing from overview");
    require(!withAll.contains("Grafikkarten-Steuerung"),"component with absent packages listed");
    require(withAll.contains("Deine Auswahl"),"selection section missing");
    require(withAll.contains("LibreOffice"),"selected app missing from overview");
    require(!withAll.contains("Steam"),"unselected app listed");
    const QString unknown = widget.installOverviewHtml({}, false);
    require(unknown.contains("Grafikkarten-Steuerung"),"without a package list all components are shown");
    widget.setGerman(false); app.processEvents();
    require(widget.installOverviewHtml({}, false).contains("Your selection"),"English overview missing");
    require(widget.findChild<QAbstractButton*>("showOverview")!=nullptr,"overview button missing");
    widget.setGerman(true);

    if(argc>2)widget.grab().save(QString::fromLocal8Bit(argv[2]));
    std::cout<<"PASS: overview lists base components and selection, recommended/minimal/gaming profiles, filter preserves selection, required apps, invalid imports, portable profile roundtrip, German rendering\n";
    return 0;
}
