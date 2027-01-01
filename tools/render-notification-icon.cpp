// SPDX-License-Identifier: GPL-3.0-or-later
#include <QCoreApplication>
#include <QImage>
#include <QPainter>
#include <QSvgRenderer>

int main(int argc,char **argv)
{
    QCoreApplication app(argc,argv);
    if(argc!=3)return 1;
    QSvgRenderer svg(QString::fromLocal8Bit(argv[1]));
    if(!svg.isValid())return 2;
    QImage image(128,128,QImage::Format_ARGB32_Premultiplied);
    image.fill(Qt::transparent);
    QPainter painter(&image);
    svg.render(&painter);
    painter.end();
    return image.save(QString::fromLocal8Bit(argv[2]),"PNG")?0:3;
}
