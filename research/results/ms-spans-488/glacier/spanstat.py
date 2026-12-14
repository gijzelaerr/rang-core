import sys,re
rows=[tuple(map(int,re.findall(r"\d+",l)[1:])) for l in open(sys.argv[1],errors="replace") if l.startswith("PROBE488")]
# (sel,np,runs,comps)
loops=len(rows); comps=sum(r[3] for r in rows); work=sum(r[1]*r[3] for r in rows); spanwork=sum(r[2]*r[3] for r in rows)
print("loops",loops,"components",comps,"sum np",sum(r[1] for r in rows),"sum runs",sum(r[2] for r in rows))
print("pixel-updates (np x comps) %.3e"%work,"span-visits %.3e"%spanwork,"work-weighted mean run length %.3f"%(work/max(spanwork,1)))
print("plain mean run length %.3f"%(sum(r[1] for r in rows)/sum(r[2] for r in rows)))
big=sorted(rows,key=lambda r:-r[1]*r[3])[:8]
for r in big: print("  sel %d np %d runs %d comps %d  len %.2f"%(r+(r[1]/r[2],)))
