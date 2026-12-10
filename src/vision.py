from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from occluded_fight import OccludedFight


@dataclass
class Reading:
    active: bool = False
    zero: bool = False
    seconds: int | None = None
    idle: bool = False
    skip: tuple[int,int] | None = None
    focus: int | None = None
    buff: bool = False
    waiting: bool = False
    bite: bool = False
    bar: bool = False
    circle: float | None = None
    fish: float | None = None
    reward: bool = False
    rail_visible: bool = False
    bar_ended: bool = False
    skip_pending: bool = False


def gray(im):
    return cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)


def match(im, tpl):
    if im.shape[0] < tpl.shape[0] or im.shape[1] < tpl.shape[1]:
        return 0., (0, 0)
    _, score, _, pos = cv2.minMaxLoc(cv2.matchTemplate(im, tpl, cv2.TM_CCOEFF_NORMED))
    return score, pos


class Vision:
    """Normalize the PC fishing HUD to half the reference recording's width."""
    def __init__(self):
        with np.load(Path(__file__).with_name("ui.npz")) as data:
            self.tpl = {k: cv2.resize(gray(a), None, fx=.5, fy=.5,
                                      interpolation=cv2.INTER_AREA) for k, a in data.items()}
            self.focus_label = gray(data['focus'])
            medal=gray(data['focus_medal'])
            self.focus_scales=(1.,.85,1.15,.72,1.32,1.52,.62)
            self.meter_labels={s:cv2.resize(self.focus_label,None,fx=.5*s,fy=.5*s,
                                interpolation=cv2.INTER_AREA) for s in self.focus_scales}
            self.meter_medals={s:cv2.resize(medal,None,fx=.8*s,fy=.8*s,
                                interpolation=cv2.INTER_AREA) for s in self.focus_scales}
            self.buff_icons={s:cv2.resize(gray(data['buff']),None,fx=.5*s,fy=.5*s,
                              interpolation=cv2.INTER_AREA) for s in self.focus_scales}
            self.normal_medal=cv2.resize(medal,(15,15),interpolation=cv2.INTER_AREA)
            self.meter_scale=1.
            self.digits = [gray(data[f'digit{i}']) for i in range(10)]
            coin = gray(data['reward_coin'])
            self.inches=gray(data['reward_inches'])
            star=gray(data['reward_star'])
            self.score_stars=[cv2.resize(star,None,fx=s,fy=s) for s in (1.,1.1,1.45,2.2)]
            self.reward_coins = [cv2.resize(coin, None, fx=s, fy=s)
                                 for s in (1., 1.18, .88, 1.45, 1.75, 2.25, 2.85)]
            self.skip_words=[]
            # Match the four characters themselves; chevrons and the pointer vary.
            glyph=gray(data['skip_animation'][:,:56])
            kernel=np.ones((5,5),np.uint8)
            for scale in np.geomspace(.55,2.8,28):
                text=cv2.resize(glyph,None,fx=scale,fy=scale,interpolation=cv2.INTER_LINEAR)
                self.skip_words.append(cv2.subtract(text,cv2.erode(text,kernel)))
            self.bangs = []
            for name in ('bang2', 'bang3', 'bang1', 'bang_short'):
                a = data[name]
                blue = cv2.subtract(a[:,:,0], a[:,:,2])
                for scale in (.34,.43,.50,.59,.67):
                    self.bangs.append(cv2.resize(blue,None,fx=scale,fy=scale))
                if name in ('bang1','bang2','bang3'):
                    for scale in (.24,.28,.82,1.05):
                        self.bangs.append(cv2.resize(blue,None,fx=scale,fy=scale,
                                                     interpolation=cv2.INTER_AREA))
            triple=data['bang3']
            triple=cv2.subtract(triple[:,:,0],triple[:,:,2])
            self.triples=[cv2.resize(triple,None,fx=s,fy=s) for s in (.33,.42,.51,.61,.73)]
            flash=data['triple_flash']
            flash=cv2.subtract(flash[:,:,0],flash[:,:,2])
            self.triples.extend(cv2.resize(flash,None,fx=s,fy=s) for s in (.85,1.,1.18))
            self.bangs=[(t,t>max(65,.67*t.max())) for t in self.bangs]
            self.triples=[(t,t>max(65,.67*t.max())) for t in self.triples]
        fish=self.tpl['fish_free']
        self.occluded_fight = OccludedFight(fish)
        self.fish_templates=[cv2.resize(fish,None,fx=s,fy=s) for s in (1.,.78,1.16)]
        angles=np.arange(24)*np.pi/12
        self.disk_x=np.rint(21*np.cos(angles)).astype(int)
        self.disk_y=np.rint(21*np.sin(angles)).astype(int)
        self.transform = None
        self.shape = None
        self.viewport=None
        self.last_skip_check=-1.
        self.skip_candidate=None
        self.skip_confirmed=None
        self.rail_y=None
        self.circle_x=None
        self.rail_confirmed=False

    def find_skip(self,frame,t):
        if t-self.last_skip_check<.12:
            return self.skip_confirmed
        old=self.skip_candidate if t-self.last_skip_check<.5 else None
        self.last_skip_check=t
        h,w=frame.shape[:2]
        left=int(w*.68)
        scale=960/w
        area=cv2.resize(gray(frame[:int(h*.37),left:]),None,fx=scale,fy=scale,
                        interpolation=cv2.INTER_AREA)
        # Match the actual "跳过动画 >>" label across HUD sizes and moving backgrounds.
        area=cv2.subtract(area,cv2.erode(area,np.ones((5,5),np.uint8)))
        best_score=0.
        point=None
        for word in self.skip_words:
            score,(x,y)=match(area,word)
            if score>max(.73,best_score):
                best_score=score
                point=(left+round((x+word.shape[1]/2)/scale),round((y+word.shape[0]/2)/scale))
        self.skip_candidate=point
        self.skip_confirmed=point if point and old and abs(old[0]-point[0])+abs(old[1]-point[1])<12/scale else None
        return self.skip_confirmed

    def frame_viewport(self,frame):
        # PC HUD baseline in the recording is 1920 wide, with 182px above the
        # game image. Live client captures usually start directly at the HUD.
        h,w=frame.shape[:2]
        if self.viewport is not None and self.viewport[0]==(h,w):
            return self.viewport[1]
        # OBS may pad either side of a windowed client. Detect its visible width.
        columns=np.flatnonzero((frame[h//2:3*h//4:8].max(axis=2)>12).mean(axis=0)>.55)
        left,right=0,w
        if columns.size and columns[-1]-columns[0]>.72*w:
            left,right=int(columns[0]),int(columns[-1])+1
        strip=frame[:h//3, left+(right-left)//8:right-(right-left)//8:16]
        visible=np.flatnonzero(np.mean(np.max(strip,axis=2)>12,axis=1)>.55)
        top=int(visible[0]) if visible.size else 0
        bounds=(left,top,right,h)
        self.viewport=((h,w),bounds)
        return bounds

    def use_window_layout(self,frame):
        self.viewport=None
        left,top,right,_=self.frame_viewport(frame)
        k=960/(right-left)
        self.transform=np.float32([[k,0,-k*left],[0,k,91-k*top]])
        self.shape=frame.shape[:2]
        self.rail_y=None
        self.rail_confirmed=False

    def catch_reward(self,g,hsv):
        # A catch shows a horizontal gold card and a star coin before the score.
        # Both move right and scale down during the first frames of the reveal.
        area=g[203:327,422:624]
        for star in self.score_stars:
            score,(x,y)=match(area,star)
            if score>.80:
                cx=422+x+star.shape[1]//2
                cy=203+y+star.shape[0]//2
                plus=hsv[cy-12:cy+13,cx+15:cx+86]
                bright=cv2.inRange(plus,(8,42,142),(40,255,255))
                if np.count_nonzero(bright)>.075*bright.size:
                    return True
        score,(x,y)=match(g[226:328,438:569],self.inches)
        if score>.78:
            badge=hsv[226+y-16:226+y+9,438+x-110:438+x+16]
            if cv2.inRange(badge,(5,38,80),(42,255,255)).mean()>90:
                return True
        for coin in self.reward_coins:
            score,(x,y)=match(area,coin)
            if score<.70:
                continue
            width=coin.shape[1]
            cx=422+x+width//2
            cy=203+y+coin.shape[0]//2
            strip=hsv[cy-9:cy+10,cx-145:cx-24]
            gold=cv2.inRange(strip,(5,35,90),(40,255,255))
            if np.count_nonzero(gold)>.32*gold.size:
                return True
            # Level-up messages can cover the middle of the card. The gold
            # "+score" immediately to the right of the star coin is still visible.
            plus=hsv[cy-coin.shape[0]//2:cy+coin.shape[0]//2+1,
                     cx+round(.56*width):cx+round(1.9*width)]
            bright=cv2.inRange(plus,(10,50,155),(38,255,255))
            if score>.75 and np.count_nonzero(bright)>.08*bright.size:
                return True
        return False

    def calibrate(self, frame):
        h, w = frame.shape[:2]
        x0, x1 = int(.26*w), int(.49*w)
        y1 = int(.48*h)
        region = gray(cv2.resize(frame[:y1, x0:x1], None, fx=.5, fy=.5))
        def probe(scale):
            tpl = cv2.resize(self.focus_label, None, fx=scale*.5, fy=scale*.5,
                             interpolation=cv2.INTER_AREA)
            score, (x,y) = match(region, tpl)
            return score, scale, x0+2*x, 2*y
        best = max(probe(s) for s in np.geomspace(.35, 2.5, 24))
        if best[0] < .53:
            return False
        best = max([best] + [probe(best[1]*k) for k in (.96,.98,1.02,1.04)])
        if best[0] < .66:
            return False
        _, scale, x, y = best
        k = .5/scale
        self.transform = np.float32([[k,0,379.5-k*x],[0,k,163-k*y]])
        self.shape = frame.shape[:2]
        self.rail_y=None
        self.rail_confirmed=False
        return True

    @staticmethod
    def rail_edges(g,row):
        # Check both long horizontal borders at the last tracked height. The
        # dark top edge and bright lower edge remain visible behind a lost fish.
        patch=g[row-19:row+20,325:636:2].astype(np.int16)
        near=patch[1:-1]-patch[:-2]
        far=patch[2:]-patch[:-2]
        top=np.minimum(near[2:13],far[2:13])<=-5
        bottom=np.maximum(near[24:36],far[24:36])>=5
        return top.mean(axis=1).max()>.61 and bottom.mean(axis=1).max()>.61

    def rail_caps(self,g,row=None):
        top,bottom=(184,365) if row is None else (row-17,row+18)
        ends=[]
        for left,name in ((277,'cap_l'),(629,'cap_r')):
            quality,(_,y)=match(g[top:bottom,left:left+54],self.tpl[name])
            ends.append((quality,top+y+13))
        (a,ay),(b,by)=ends
        paired=min(a,b)>.58 and max(a,b)>.67 and abs(ay-by)<=3
        return max(ends),paired

    def countdown(self,g):
        roi=g[110:145,438:521]
        bw=np.uint8(roi>166)*255
        boxes=sorted(cv2.boundingRect(c) for c in
                     cv2.findContours(bw,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0])
        boxes=[b for b in boxes if 4<=b[2]<=13 and 10<=b[3]<=15]
        if len(boxes)!=4 or max(b[1] for b in boxes)-min(b[1] for b in boxes)>2:
            return None
        values=[]
        for x,y,w,h in boxes:
            glyph=cv2.resize(bw[y:y+h,x:x+w],(16,24))
            scores=[cv2.mean(cv2.absdiff(glyph,d))[0] for d in self.digits]
            digit=int(np.argmin(scores))
            if scores[digit]>80:
                return None
            values.append(digit)
        minutes=10*values[0]+values[1]
        seconds=10*values[2]+values[3]
        if minutes<10 and seconds<60:
            return 60*minutes+seconds

    def station_seconds(self,g,img):
        value=self.countdown(g)
        if value is not None:
            return value
        # In the last seconds the white digits turn red and can fall below
        # the grayscale threshold while the fishing HUD remains on screen.
        roi=img[110:145,438:521]
        red=cv2.subtract(roi[:,:,2],cv2.max(roi[:,:,0],roi[:,:,1]))
        if np.count_nonzero(red>24)>24:
            value=self.countdown(img[:,:,2])
            if value is not None and value<=10:
                return value

    @staticmethod
    def stem_and_dot(ink):
        # The inner cyan paint keeps the stem and dot separate even when the
        # pale outlines of several tilted marks touch each other.
        contours=cv2.findContours(ink,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
        stems=[]
        dots=[]
        for contour in contours:
            x,y,w,h=cv2.boundingRect(contour)
            if 2<=h<=36 and .60<=w/h<=1.65:
                if cv2.contourArea(contour)>=.40*(h-1)*(w-1):
                    dots.append((x+w/2,y,w,h))
            elif 8<=h<=112 and .19<=w/h<=.66:
                stems.append((x,y,w,h))
        for x,y,w,h in stems:
            nearby=[cx for cx,dy,dw,dh in dots if y+h-1<=dy<=y+1.25*h
                    and .10*h<=dh<=.34*h and .10*h<=dw<=.36*h
                    and x-.22*h<=cx<=x+w+.22*h]
            if not nearby:
                continue
            stem=ink[y:y+h,x:x+w]
            upper=np.flatnonzero(stem[round(.18*h)])
            lower=np.flatnonzero(stem[round(.82*h)])
            if upper.size<max(2,.17*h) or lower.size<max(1,.09*h):
                continue
            if not .36<=lower.size/upper.size<=.92 or upper.size>.48*h:
                continue
            start=(int(upper[0])+int(upper[-1]))/2
            end=(int(lower[0])+int(lower[-1]))/2
            tip=x+end+.50*(end-start)
            if abs(end-start)<=.32*h and any(abs(cx-tip)<=max(1.5,.11*h) for cx in nearby):
                return True
        return False

    def bite_prompt(self,img,hsv):
        ink=cv2.inRange(hsv,(90,140,117),(116,255,255))
        if self.stem_and_dot(ink):
            return True
        # During the compressed first frames the dot can fuse with the stem.
        blue=cv2.inRange(hsv,(91,85,96),(119,255,255))
        groups=cv2.dilate(blue,np.ones((7,9),np.uint8))
        for c in cv2.findContours(groups,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(c)
            if not (9<=w<=118 and 13<=h<=99 and .22<w/h<2.55):
                continue
            # Water and thin blue HUD lettering produce many sparse islands.
            # A fading cue can lose saturation but still fills its silhouette.
            area=max(1,(w-8)*(h-6))
            if (cv2.countNonZero(ink[y:y+h,x:x+w])<max(3,.02*area)
                    and cv2.countNonZero(blue[y:y+h,x:x+w])<max(8,.32*area)):
                continue
            x0,y0=max(0,x-12),max(0,y-10)
            patch=img[y0:y+h+10,x0:x+w+12]
            chroma=cv2.subtract(patch[:,:,0],patch[:,:,2])
            sets=(self.triples,self.bangs) if w>=27 and h>=17 and w/h>.85 else (self.bangs,)
            for templates in sets:
                for t,core in templates:
                    score,(px,py)=match(chroma,t)
                    threshold=.72 if templates is self.triples else (.85 if min(h,t.shape[0])>=20 else .93)
                    if score<=threshold:
                        continue
                    sx,sy=x0+px,y0+py
                    # Check ink at the actual matched strokes. Nearby blue UI
                    # lettering can have a similar outline but a pale fill.
                    strong=ink[sy:sy+t.shape[0],sx:sx+t.shape[1]][core]
                    if strong.size and np.count_nonzero(strong)>=.4*strong.size:
                        return True
                    weak=blue[sy:sy+t.shape[0],sx:sx+t.shape[1]][core]
                    if score>.90 and weak.size and np.count_nonzero(weak)>=.68*weak.size:
                        return True
        return False

    def client_bite(self,frame,banner=False):
        # The cue follows the character horizontally. The supplied strip spans
        # about 14–41% of client height; keep a margin for the animated glyph.
        _,top,_,bottom=self.frame_viewport(frame)
        height=bottom-top
        band=frame[top+int(height*.13):top+max(1,round(height*.445))]
        h,w=band.shape[:2]
        image=band if w==960 else cv2.resize(band,(960,max(1,round(960*h/w))),
                                              interpolation=cv2.INTER_AREA if w>960 else cv2.INTER_LINEAR)
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
        if self.bite_prompt(image,hsv):
            return True
        if not banner:
            return False
        # Dark blue water can connect the old color mask to the UI. Use only
        # bright blue strokes to find candidates, then verify all three glyphs.
        bright=cv2.inRange(hsv,(90,98,165),(116,255,255))
        groups=cv2.dilate(bright,np.ones((5,9),np.uint8))
        for contour in cv2.findContours(groups,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h=cv2.boundingRect(contour)
            if not (24<=w<=100 and 18<=h<=86 and .85<=w/h<=2.25):
                continue
            x0,y0=max(0,x-10),max(0,y-10)
            patch=image[y0:y+h+10,x0:x+w+10]
            chroma=cv2.subtract(patch[:,:,0],patch[:,:,2])
            for tpl,core in self.triples:
                score,(px,py)=match(chroma,tpl)
                if score<.80:
                    continue
                ox,oy=x0+px,y0+py
                ink=bright[oy:oy+tpl.shape[0],ox:ox+tpl.shape[1]]
                thirds=np.array_split(core,3,axis=1)
                if all(np.mean(part[mask])>=125 for part,mask in
                       zip(np.array_split(ink,3,axis=1),thirds)):
                    return True
        return False

    def focus_meter(self,img,g,hsv):
        label_area=g[122:225,307:450]
        scales=(self.meter_scale,*(s for s in self.focus_scales if s!=self.meter_scale))
        best=(0.,0.,(0,0))
        for s in scales:
            score,pos=match(label_area,self.meter_labels[s])
            if score>best[0]:
                best=(score,s,pos)
            if score>.89:
                break
        score,s,(x,y)=best
        if score<.73:
            # The lower edge of /10 can be covered by a window or a notification.
            part=self.meter_labels[self.meter_scale][:-2]
            partial,pos=match(label_area,part)
            if partial>.79:
                score,s,(x,y)=partial,self.meter_scale,pos
        if score>=.73:
            self.meter_scale=s
            cx,cy=307+x+42*s,122+y+9*s
            # Kerning and UI scale can move the last slot by more than a
            # radius. Measure the actual spacing from adjacent lit medallions.
            pitch=18.75*s
            left=round(cx-.7*pitch)
            band=hsv[round(cy-.30*pitch):round(cy+.32*pitch)+1,left:round(cx+10*pitch)]
            mask=cv2.inRange(band,(3,50,55),(43,255,255))
            edges=np.flatnonzero(np.diff(np.r_[False,mask.mean(axis=0)>59,False]))
            centers=[left+(a+b-1)/2 for a,b in edges.reshape(-1,2) if .30*pitch<b-a<1.04*pitch]
            if centers and abs(centers[0]-cx)<.5*pitch:
                cx=centers[0]
                gaps=np.diff(centers)
                adjacent=gaps[(gaps>.78*pitch)&(gaps<1.24*pitch)]
                if adjacent.size:
                    pitch=float(adjacent.mean())
            count=self.count_medals(img,cx,cy,pitch)
            if count is not None:
                return count,round(cy),s

        # A hidden /10 can still leave a row of identical gold medallions.
        # Three aligned matches establish an origin and the actual slot spacing.
        top,left=122,337
        area=g[top:226,left:700]
        colors=cv2.inRange(hsv[top:226,left:700],(3,50,55),(43,255,255))
        if cv2.countNonZero(colors)<45:
            return None,None,None
        for s in scales:
            medal=self.meter_medals[s]
            response=cv2.matchTemplate(area,medal,cv2.TM_CCOEFF_NORMED)
            ys,xs=np.where((response>.77)&(response==cv2.dilate(response,np.ones((5,5),np.uint8))))
            points=sorted((int(x)+medal.shape[1]//2,int(y)+medal.shape[0]//2) for x,y in zip(xs,ys)
                          if cv2.mean(colors[y:y+medal.shape[0],x:x+medal.shape[1]])[0]>42)
            for i,(x,y) in enumerate(points):
                for bx,by in points[i+1:]:
                    pitch=bx-x
                    if pitch>22*s: break
                    if pitch<16*s or abs(by-y)>2: continue
                    if not any(abs(tx-bx-pitch)<=2 and abs(ty-y)<=2 for tx,ty in points[i+2:]):
                        continue
                    count=self.count_medals(img,left+x,top+y,pitch)
                    if count is not None and count>=3:
                        return count,top+y,pitch/18.75
        return None,None,None

    def count_medals(self,img,cx,cy,pitch):
        # Normalize the whole row, with a little room to search around each slot.
        k=pitch/20
        mapping=np.float32([[k,0,cx-10*k],[0,k,cy-10*k]])
        strip=cv2.warpAffine(img,mapping,(200,21),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
        g=gray(strip)
        gold=cv2.inRange(cv2.cvtColor(strip,cv2.COLOR_BGR2HSV),(3,50,55),(43,255,255))
        coverage=cv2.boxFilter(gold,-1,(9,9))[7:14].reshape(7,10,20)[:,:,6:15].max(axis=(0,2))
        cells=gold[5:16].reshape(11,10,20)
        # A real row alternates gold faces and gaps. The upper half can remain
        # readable when a panel occludes the lower half of every medallion.
        gaps=np.maximum(cells[:,:,:3].mean(axis=(0,2)),cells[:,:,-3:].mean(axis=(0,2)))
        scores=cv2.matchTemplate(g,self.normal_medal,cv2.TM_CCOEFF_NORMED)
        shape=np.array([scores[:,max(0,i*20-1):min(scores.shape[1],i*20+9)].max()
                        for i in range(10)])
        solid=((coverage>=99)&((coverage-gaps>32)|(shape>.36)))|((coverage>=40)&(shape>.60))
        confirmed=(coverage>=42)&(shape>.68)
        count=0
        for i,filled in enumerate(solid):
            if not filled:
                # A glint or a crossed fishing line can hide one middle slot.
                if i==9 or not confirmed[i+1]:
                    break
            count=i+1
        if count==0:
            # Empty slots have a darker center than the bar directly above.
            # This also rejects spurious /10 matches outside the fishing HUD.
            centers=np.arange(10,200,20)
            contrast=g[:3,centers].mean(axis=0)-g[7:14,centers].mean(axis=0)
            if np.count_nonzero(contrast>4)<6:
                return None
        return count

    def read(self, frame, seeking_bite=False, assist=False, acquire=False):
        r = Reading()
        if self.transform is None or frame.shape[:2] != self.shape:
            return r
        img = cv2.warpAffine(frame, self.transform, (960, 535))
        g = gray(img)
        # The four digits can shift horizontally by a few pixels with font kerning.
        r.zero = (match(g[115:140,448:480], self.tpl['zeros_l'])[0] > .92 and
                  match(g[115:140,480:511], self.tpl['zeros_r'])[0] > .92)
        hsv = cv2.cvtColor(img,cv2.COLOR_BGR2HSV)
        r.focus,cy,scale=self.focus_meter(img,g,hsv)
        if cy is not None:
            top=cy+round(16*scale)
            area=g[top:cy+round(64*scale),432:530]
            tpl=self.buff_icons[min(self.focus_scales,key=lambda s:abs(s-scale))]
            score,(x,y)=match(area,tpl)
            icon=hsv[top+y:top+y+tpl.shape[0],432+x:432+x+tpl.shape[1]]
            r.buff=score>.70 and cv2.inRange(icon,(33,52,52),(88,255,255)).mean()>34
        banner=(assist or acquire) and not r.zero and r.focus is not None and self.occluded_fight.has_banner(hsv)
        if seeking_bite and self.client_bite(frame,banner=banner):
            r.active=r.waiting=r.bite=True
            r.reward=r.focus is not None and self.catch_reward(g,hsv)
            r.seconds=self.station_seconds(g,img)
            return r
        if banner:
            overlap=self.occluded_fight.locate(img,g)
            # A late scorecard may arrive before we latched the bite. A YOLO
            # ring plus a real end cap on the same row identifies the new fight.
            if overlap is not None and not assist:
                (quality,row),_=self.rail_caps(g,overlap[1])
                if quality<.64 or abs(row-overlap[1])>5:
                    overlap=None
            if overlap is not None and (seeking_bite or not self.client_bite(frame)):
                self.set_assisted_track(r,overlap)
                r.seconds=self.station_seconds(g,img)
                return r
            if assist and self.rail_confirmed and self.rail_y is not None and overlap is None:
                # During a change of scorecards the ring may vanish for a frame
                # while the pointed end of this same rail is still visible.
                (quality,row),_=self.rail_caps(g,self.rail_y)
                if quality>=.60 and abs(row-self.rail_y)<=5:
                    self.rail_y=row
                    r.rail_visible=r.waiting=r.active=True
                    r.seconds=self.station_seconds(g,img)
                    return r
        tracked_before=self.rail_y is not None
        if self.rail_y is not None:
            cy=self.rail_y
            if self.track(g,hsv,cy,r,near=self.circle_x) or self.track(g,hsv,cy,r):
                r.active=r.waiting=True
                r.seconds=self.station_seconds(g,img)
                return r
            if ((self.rail_edges(g,cy) or self.rail_caps(g,cy)[1])
                    and not self.catch_reward(g,hsv)):
                if assist and not banner and not r.zero and r.focus is not None:
                    # At the travel limit the ring can go dark. The legacy
                    # tracker still sees the rail, so retry only its missing pair.
                    pair=self.occluded_fight.locate(img,g)
                    if pair is not None and pair[2] is not None and abs(pair[1]-cy)<=6:
                        self.set_assisted_track(r,pair)
                self.rail_confirmed=True
                r.active=r.waiting=r.rail_visible=True
                r.seconds=self.station_seconds(g,img)
                return r
            self.rail_y=None
            self.rail_confirmed=False
        # "取消" can move with the UI layout. Require both its color and its cross.
        red = cv2.inRange(hsv[200:520], (0,92,53),(12,255,239))
        red |= cv2.inRange(hsv[200:520], (168,92,53),(179,255,239))
        contours,_ = cv2.findContours(red,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            x,y,w,h = cv2.boundingRect(c)
            # The smaller right-hand red cross belongs to a skill.
            if x>605 and w<=46 and h<=49:
                continue
            if 32 <= w <= 68 and 32 <= h <= 70:
                y += 200
                patch=g[max(0,y-3):y+h+5,max(0,x-3):x+w+4]
                if match(patch,self.tpl['cancel'])[0] > .63:
                    r.waiting=True
                    break

        # Each blue exclamation mark has a tall tapered stem. Single/double/triple
        # prompts are all valid, but an unrelated patch of blue water is not.
        r.active = r.focus is not None or r.waiting
        if r.active or seeking_bite or tracked_before:
            r.seconds=self.station_seconds(g,img)
            if r.seconds==0:
                r.zero=(match(g[111:142,443:485],self.tpl['zeros_l'])[0]>.68 and
                        match(g[111:142,475:520],self.tpl['zeros_r'])[0]>.68) or r.zero
        if r.focus is not None and not r.waiting:
            r.idle=match(g[170:312,689:905],self.tpl['idle_eye'])[0]>.64
        if r.active and not seeking_bite and self.client_bite(frame):
            r.bite=r.waiting=True
            r.idle=False
            r.reward=r.focus is not None and self.catch_reward(g,hsv)
            return r
        if r.focus is not None:
            r.reward=self.catch_reward(g,hsv)
        if not r.reward and not r.bite:
            (quality,cy),paired=self.rail_caps(g)
            if ((quality>.63 and self.track(g,hsv,cy,r)) or
                    (r.active and not r.idle and self.track(g,hsv,None,r))):
                r.active=r.waiting=True
                r.bite=False
                r.idle=False
            elif paired and self.rail_edges(g,cy):
                self.rail_y=cy
                self.rail_confirmed=True
                r.active=r.waiting=r.rail_visible=True
                r.idle=False
        r.bar_ended=tracked_before and not (r.bar or r.rail_visible)
        return r

    def set_assisted_track(self,r,pair):
        r.circle,self.rail_y,r.fish=pair
        self.circle_x=r.circle
        self.rail_confirmed=True
        r.bar=r.fish is not None
        r.rail_visible=r.waiting=r.active=True

    def track(self,g,hsv,cy,r,near=None):
        left,right=261,700
        if near is not None:
            left=max(left,int(near)-74)
            right=min(right,int(near)+75)
        top,bottom=(166,377) if cy is None else (cy-42,cy+43)
        area=g[top:bottom,left:right]
        gold=cv2.inRange(hsv[top:bottom,left:right],(7,38,44),(43,255,255))
        if cy is None and cv2.boxFilter(gold,-1,(27,27)).max()<145:
            return False
        circles=cv2.HoughCircles(area,cv2.HOUGH_GRADIENT,1,24,param1=70,param2=22,
                                 minRadius=27,maxRadius=36)
        if circles is None:
            return False
        for x,y,rad in circles[0]:
            ix,iy=int(x),int(y)
            row=top+iy
            if not (294<=left+x<=667 and 190<=row<=350 and 21<=iy<len(gold)-21):
                continue
            if cy is not None and abs(row-cy)>5:
                continue
            if not 21<=ix<gold.shape[1]-21:
                continue
            if np.count_nonzero(gold[iy+self.disk_y,ix+self.disk_x])<12:
                continue
            # Match the fish on the ring's horizontal axis. Bright HUD lettering
            # above or below the rail cannot displace the actual target.
            best=0.
            for tpl in self.fish_templates:
                start=row-tpl.shape[0]//2-8
                area_fish=g[start:start+tpl.shape[0]+17,270:699]
                score,(fx,_)=match(area_fish,tpl)
                if score>best:
                    best,fish=score,270+fx+tpl.shape[1]/2
            if best>.49:
                r.bar=True
                r.circle=float(left+x)
                self.circle_x=r.circle
                r.fish=fish
                self.rail_y=row
                self.rail_confirmed=self.rail_confirmed or self.rail_edges(g,row)
                r.rail_visible=self.rail_confirmed
                return True
        return False
