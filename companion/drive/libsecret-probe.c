// SPDX-License-Identifier: GPL-3.0-or-later
// Independent control using libsecret's public API in the exact installed Flatpak.
#include <libsecret/secret.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const SecretSchema schema = {
    "io.github.izbhle.pdesktop.synthetic-readiness-control",
    SECRET_SCHEMA_NONE,
    { {"service",SECRET_SCHEMA_ATTRIBUTE_STRING}, {"name",SECRET_SCHEMA_ATTRIBUTE_STRING}, {NULL,0} },
};
int main(int argc,char **argv) {
    if (argc!=2) return 2;
    const char *service="io.github.izbhle.pdesktop.synthetic-readiness-control", *name="fixture";
    GError *error=NULL;
    char *value=NULL, *existing=NULL;
    size_t capacity=0;
    int success=0;
    if (!strcmp(argv[1],"set") || !strcmp(argv[1],"equal")) {
        ssize_t n=getline(&value,&capacity,stdin);
        if(n<33) goto finish;
        if(value[n-1]=='\n') value[n-1]='\0';
        if(!strcmp(argv[1],"set"))
            success=secret_password_store_sync(&schema,SECRET_COLLECTION_DEFAULT,"Synthetic readiness control",
                value,NULL,&error,"service",service,"name",name,NULL);
        else {
            existing=secret_password_lookup_sync(&schema,NULL,&error,"service",service,"name",name,NULL);
            success=existing && !strcmp(existing,value);
        }
    } else if(!strcmp(argv[1],"absent")) {
        existing=secret_password_lookup_sync(&schema,NULL,&error,"service",service,"name",name,NULL);
        success=existing==NULL && error==NULL;
    } else if(!strcmp(argv[1],"delete")) {
        success=secret_password_clear_sync(&schema,NULL,&error,"service",service,"name",name,NULL);
    } else return 2;
finish:
    if(value) { memset(value,0,capacity); free(value); }
    if(existing) secret_password_free(existing);
    if(error) { g_error_free(error); success=0; }
    puts(success?"SECRET_OK":"SECRET_BLOCKED");
    return success?0:3;
}
