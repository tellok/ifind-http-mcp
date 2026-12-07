"""MacBook launcher: inject only IFIND_REFRESH_TOKEN, not the whole direnv secret set."""
import os, pathlib, re, shlex, stat, sys
def from_file(p):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,encoding="utf-8") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
            raise ValueError()
        matches=[]
        for line in f:
            m=re.match(r"^\s*(?:export\s+)?IFIND_REFRESH_TOKEN\s*=\s*(.*)$",line)
            if m:
                v=shlex.split(m.group(1),comments=True,posix=True)
                if len(v)!=1: raise ValueError()
                matches.append(v[0])
    if len(matches)!=1 or not matches[0]:raise ValueError()
    return matches[0]
if __name__=="__main__":
    if not os.environ.get("IFIND_REFRESH_TOKEN"):
        try:
            envpath=pathlib.Path.home()/".config/direnv/credentials/eastmoney.env"
            os.environ["IFIND_REFRESH_TOKEN"]=from_file(envpath)
        except (OSError,ValueError):
            # Leave discovery available even if the credential is absent or invalid.
            print("iFinD: IFIND_REFRESH_TOKEN not available in environment or protected credential file.",file=sys.stderr)
    os.execv(sys.executable,[sys.executable,str(pathlib.Path(__file__).with_name("server.py"))])
