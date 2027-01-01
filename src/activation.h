// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QLocalServer>
#include <functional>
class Activation final {
public:
    enum class Result { Primary, Relayed, Failed };
    Activation(const QString &path,const QString &lockPath);
    ~Activation();
    Result start();
    void onRestore(std::function<void()> callback);
private:
    QString path_,lockPath_;
    int lock_=-1;
    bool owns_=false;
    QLocalServer server_;
    std::function<void()> restore_;
};
