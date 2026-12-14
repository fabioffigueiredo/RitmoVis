import cv2, numpy as np, csv, os, math
import mediapipe as mp
BASE = os.path.expanduser("~/workspace/ritmovis-work/data")
def angle(a,b,c):
    a,b,c=np.array(a),np.array(b),np.array(c); v1,v2=a-b,c-b
    return math.degrees(math.acos(max(-1,min(1,np.dot(v1,v2)/(np.linalg.norm(v1)*np.linalg.norm(v2)+1e-9)))))
for vid in sorted(os.listdir(f"{BASE}/pexels")):
    if not vid.endswith(".mp4"): continue
    cap=cv2.VideoCapture(f"{BASE}/pexels/{vid}"); fps=cap.get(cv2.CAP_PROP_FPS) or 25
    rows=[]; frames=[]
    with mp.solutions.pose.Pose(static_image_mode=False, model_complexity=1,
            min_detection_confidence=0.5, min_tracking_confidence=0.5) as pose:
        i=0
        while True:
            ok,fr=cap.read()
            if not ok: break
            if i%2==0:
                h,w=fr.shape[:2]; scale=640/max(h,w)
                small=cv2.resize(fr,(int(w*scale),int(h*scale)))
                res=pose.process(cv2.cvtColor(small,cv2.COLOR_BGR2RGB)); t=i/fps
                if res.pose_landmarks:
                    L=res.pose_landmarks.landmark
                    def p(j): return (L[j].x,L[j].y)
                    kl,kr=angle(p(23),p(25),p(27)),angle(p(24),p(26),p(28))
                    hl,hr=angle(p(11),p(23),p(25)),angle(p(12),p(24),p(26))
                    vis=float(np.mean([L[j].visibility for j in (23,24,25,26,27,28)]))
                    rows.append([t,kl,kr,(kl+kr)/2,hl,hr,vis])
                else: rows.append([t]+[np.nan]*6)
                if i%int(round(fps))<2: frames.append(cv2.resize(fr,(320,int(320*h/w))))
            i+=1
    cap.release()
    with open(f"{BASE}/pexels/{vid[:-4]}_angles.csv","w",newline="") as fh:
        wtr=csv.writer(fh); wtr.writerow(["t","knee_l","knee_r","knee_mean","hip_l","hip_r","vis"]); wtr.writerows(rows)
    if frames:
        hh=max(f.shape[0] for f in frames)
        frames=[cv2.copyMakeBorder(f,0,hh-f.shape[0],0,0,cv2.BORDER_CONSTANT) for f in frames]
        cols=6; rn=math.ceil(len(frames)/cols)
        sheet=np.zeros((rn*hh,cols*320,3),dtype=np.uint8)
        for idx,f in enumerate(frames):
            r,c=divmod(idx,cols); sheet[r*hh:(r+1)*hh,c*320:(c+1)*320]=f
            cv2.putText(sheet,f"{idx}s",(c*320+8,r*hh+28),cv2.FONT_HERSHEY_SIMPLEX,1,(0,255,255),2)
        cv2.imwrite(f"{BASE}/pexels/{vid[:-4]}_sheet.jpg",sheet)
    arr=np.array([r[3] for r in rows],float)
    print(vid,"samples",len(rows),"detected",int(np.sum(~np.isnan(arr))),
          "knee min/med/max",[round(float(x),1) for x in (np.nanmin(arr),np.nanmedian(arr),np.nanmax(arr))])
