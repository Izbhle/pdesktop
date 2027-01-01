// SPDX-License-Identifier: GPL-3.0-or-later
#include "activation.h"
#include <QLocalSocket>
#include <QThread>
#include <QTimer>
#include <QFile>
#include <sys/file.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>

Activation::Activation(const QString &path,const QString &lockPath):path_(path),lockPath_(lockPath) {}
Activation::~Activation()
{
    if (owns_) {
        server_.close();
        QLocalServer::removeServer(path_);
    }
    if (lock_>=0) ::close(lock_);
}
Activation::Result Activation::start()
{
    const QByteArray lockPath=QFile::encodeName(lockPath_);
    lock_=::open(lockPath.constData(),O_CREAT|O_RDWR|O_CLOEXEC|O_NOFOLLOW,0600);
    if(lock_<0) return Result::Failed;
    if(::flock(lock_,LOCK_EX|LOCK_NB)!=0) {
        if(errno!=EWOULDBLOCK && errno!=EAGAIN) return Result::Failed;
        // Bound startup race: never open a profile as the secondary.
        for(int i=0;i<30;++i) {
            QLocalSocket client;
            client.connectToServer(path_);
            if(client.waitForConnected(100)) {
                if(client.write("restore\n")!=8 || (client.bytesToWrite()>0 && !client.waitForBytesWritten(1000))) return Result::Failed;
                if(client.bytesAvailable()==0 && !client.waitForReadyRead(2000)) return Result::Failed;
                return client.readAll()=="ok\n" ? Result::Relayed : Result::Failed;
            }
            QThread::msleep(100);
        }
        return Result::Failed;
    }
    owns_=true;
    QLocalServer::removeServer(path_); // only under exclusive app-private lock
    server_.setSocketOptions(QLocalServer::UserAccessOption);
    if(!server_.listen(path_)) return Result::Failed;
    QObject::connect(&server_, &QLocalServer::newConnection, &server_, [this] {
        while(auto *client=server_.nextPendingConnection()) {
            client->setParent(&server_);
            client->setReadBufferSize(16);
            QObject::connect(client,&QLocalSocket::disconnected,client,&QObject::deleteLater);
            QTimer::singleShot(2000,client,[client]{client->disconnectFromServer();});
            auto read=[this,client]{
                if(!client->canReadLine()) return;
                const auto message=client->readLine(16);
                if(message=="restore\n" && restore_) {
                    restore_();
                    client->write("ok\n");
                    client->flush();
                }
                client->disconnectFromServer();
            };
            QObject::connect(client,&QLocalSocket::readyRead,client,read);
            read();
        }
    });
    return Result::Primary;
}
void Activation::onRestore(std::function<void()> callback) { restore_=std::move(callback); }
