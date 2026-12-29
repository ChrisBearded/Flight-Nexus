"""Positive FPS compass recognition; no OCR or saved image assets."""
FPS='On foot'
def compass_visible(frame):
    import cv2,numpy as np
    # Normalize to the tested 2560x1080 HUD scale. Other HUD scales may not match.
    im=cv2.resize(frame[:,:,:3],(512,81),interpolation=cv2.INTER_LINEAR)
    gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
    top=cv2.morphologyEx(gray,cv2.MORPH_TOPHAT,np.ones((13,7),np.uint8))
    mask=((top>24)&(gray>65)).astype(np.uint8)
    _,_,stats,_=cv2.connectedComponentsWithStats(mask[22:44,:])
    ticks=[];letters=[]
    for x,y,w,h,a in stats[1:]:
        if not (40<=x<=470 and 4<=h<=14 and 5<=y<=16):continue
        if w<=3 and h>=6 and a>=9:ticks.append(x+w/2)
        elif 3<=w<=24 and h>=7 and a>=14:letters.append((x,x+w))
    groups=[]
    for left,right in sorted(letters):
        if groups and left-groups[-1][1]<=4:groups[-1]=(groups[-1][0],max(right,groups[-1][1]))
        else:groups.append((left,right))
    labels=[(l+r)/2 for l,r in groups if 5<=r-l<=24]
    # Heading labels repeat every 30 degrees, two ticks in between.
    # Try a narrow spacing band to accommodate minor HUD size differences.
    for step in (40.,41.,41.3,42.,43.):
        for anchor in labels:
            ls={round((x-anchor)/(3*step)) for x in labels if abs((x-anchor)-round((x-anchor)/(3*step))*3*step)<=4}
            ts={round((x-anchor)/step) for x in ticks if abs((x-anchor)-round((x-anchor)/step)*step)<=4 and round((x-anchor)/step)%3!=0}
            if len(ls)>=2 and len(ts)>=2 and (max(ls)-min(ls)<=2):return True
    return False
