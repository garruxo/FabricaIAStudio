"""Short animated branding screen; existing desktop owns service lifecycle."""
import math
import os
import sys
import tkinter as tk
from pathlib import Path

def main():
    app = Path(__file__).resolve().with_name("desktop_app.py")
    root = tk.Tk()
    root.title("GÉNESIS Center")
    root.resizable(False, False)
    root.geometry("480x320")
    canvas = tk.Canvas(root, width=480, height=320, bg="#081322", highlightthickness=0)
    canvas.pack()
    cancelled = False
    def close():
        nonlocal cancelled
        cancelled = True
        root.destroy()
    root.protocol("WM_DELETE_WINDOW", close)
    def frame(i):
        canvas.delete("all")
        cx, cy = 240, 125
        points = [(cx+80*math.sin(j*math.pi/3), cy-80*math.cos(j*math.pi/3)) for j in range(6)]
        def dragon(front):
            a = i*0.13
            pts = [(cx+135*math.cos(a-j*.14), cy+42*math.sin(a-j*.14)) for j in range(22)]
            for j in range(len(pts)-1,0,-1):
                if (pts[j][1]>=cy)==front:
                    canvas.create_line(*pts[j], *pts[j-1], fill="#36bfff" if front else "#205ca0", width=max(2,12-j//2), capstyle="round")
            x,y=pts[0]
            if (y>=cy)==front:
                d=1 if -math.sin(a)>=0 else -1
                canvas.create_polygon(x-10*d,y-7,x+2*d,y-16,x+5*d,y-7,x+20*d,y,x+5*d,y+9,x-10*d,y+5,fill="#58dfff")
                canvas.create_oval(x+3*d-2,y-5,x+3*d+2,y-1,fill="white",outline="")
        canvas.create_oval(105,83,375,167,outline="#215487",width=2)
        dragon(False)
        canvas.create_polygon(*[v for p in points for v in p],fill="#102b46",outline="#40d9ff",width=3)
        for x,y in points:
            canvas.create_oval(x-5,y-5,x+5,y+5,fill="#75efff",outline="")
        canvas.create_text(cx,cy,text="G",font=("Sans",64,"bold"),fill="#80efff")
        dragon(True)
        canvas.create_text(240,245,text="GÉNESIS CENTER",font=("Sans",22,"bold"),fill="#9beaff")
        canvas.create_text(240,280,text="Abriendo espacio de producción…",fill="#b9c9da")
        if i<55:
            root.after(30,lambda:frame(i+1))
        else:
            root.destroy()
    frame(0)
    root.mainloop()
    if not cancelled:
        os.execv(sys.executable,[sys.executable,str(app)])

if __name__=="__main__":
    main()
