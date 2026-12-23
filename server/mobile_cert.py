"""Sign one fixed LAN endpoint. Root signing key exists in memory for this run only."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def openssl(*args, data=None):
    return subprocess.run(["openssl",*args],input=data,stdout=subprocess.PIPE,check=True).stdout


def issue(csr, dst):
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)/'root.pem'
        request = Path(work)/'leaf.csr'
        request.write_bytes(csr)
        ext = Path(work)/'ext'
        ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                       "extendedKeyUsage=serverAuth\nsubjectAltName=IP:192.168.0.120\n"
                       "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n")
        ca = openssl("genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:P-256")
        openssl("req","-new","-x509","-key","/dev/stdin","-sha256","-days","366",
                "-subj","/CN=StackChan Home 47822","-addext","basicConstraints=critical,CA:TRUE,pathlen:0",
                "-addext","keyUsage=critical,keyCertSign,cRLSign","-out",root,data=ca)
        leaf = openssl("x509","-req","-in",request,"-CA",root,"-CAkey","/dev/stdin",
                       "-set_serial","0x01"+os.urandom(14).hex(),"-sha256","-days","365","-extfile",ext,data=ca)
        del ca
        openssl("verify","-CAfile",root,"-verify_ip","192.168.0.120","-purpose","sslserver","/dev/stdin",data=leaf)
        with dst.open('xb') as f:
            f.write(openssl("x509","-in",root,"-outform","DER"))
        return leaf


if __name__=='__main__':
    sys.stdout.buffer.write(issue(sys.stdin.buffer.read(),Path(sys.argv[1])))
