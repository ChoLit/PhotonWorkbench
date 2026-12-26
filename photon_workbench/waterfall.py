"""Interactive orthographic waterfall, rendered with Qt without an OpenGL dependency."""
import math
import numpy as np
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W


class Waterfall(W.QWidget):
    moved=C.Signal(str)
    changed=C.Signal()

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumHeight(240)
        self.options={}
        self.origin=None
        self.lines=[]
        self.screen=[]
        self.reset()

    def reset(self):
        self.azimuth,self.elevation=((29,32),(0,88),(0,2),(84,22))[self.options.get("view",0)]
        self.zoom=1.
        self.update()

    def set_data(self,lines,xname,yname,dark):
        self.dark=dark
        self.xname=xname
        self.yname=yname
        self.lines=[]
        self.screen=[]
        valid=[(v,x,y) for v,x,y in lines if len(x)]
        if valid:
            self.xmin=min(x.min() for _,x,_ in valid)
            self.xmax=max(x.max() for _,x,_ in valid)
            self.peak=max((np.max(y[np.isfinite(y)]) for _,_,y in valid if np.isfinite(y).any()),default=0.) or 1.
            from .scan_data import numeric_depth
            depth=numeric_depth([v for v,_,_ in valid]) if self.options.get("spacing") else None
            if depth is not None:
                order=np.argsort(depth)
                valid=[valid[i] for i in order]
                depth=depth[order]
            for i,(v,x,y) in enumerate(valid):
                # Preserve extrema in each pixel-scale interval for long traces.
                if len(x)>3600:
                    block=int(np.ceil(len(x)/1200))
                    z=np.pad(y.astype(float),(0,(-len(y))%block),constant_values=np.nan).reshape(-1,block)
                    idx=np.arange(len(z))*block
                    picks=np.unique(np.r_[idx+np.where(np.isnan(z),np.inf,z).argmin(1),
                                          idx+np.where(np.isnan(z),-np.inf,z).argmax(1),
                                          idx[np.isnan(z).any(1)]+np.isnan(z).argmax(1)[np.isnan(z).any(1)]])
                    picks=picks[picks<len(x)]
                    x,y=x[picks],y[picks]
                self.lines.append((v,x,y,(x-self.xmin)/(self.xmax-self.xmin or 1),depth[i] if depth is not None else i/max(1,len(valid)-1),y/self.peak))
        self.update()

    def set_peak(self,maximum):
        self.peak=maximum
        self.lines=[(v,x,y,u,d,y/maximum) for v,x,y,u,d,_ in self.lines]
        self.update()

    def paintEvent(self,event):
        p=G.QPainter(self)
        try:
            p.setRenderHint(G.QPainter.Antialiasing)
            p.fillRect(self.rect(),G.QColor("#121c28" if getattr(self,"dark",False) else "#ffffff"))
            if self.lines:
                self.render_scene(p)
        finally:
            p.end()

    def render_scene(self,p):
        w,h=self.width(),self.height()
        a,b=map(math.radians,(self.azimuth,self.elevation))
        ca,sa,cb,sb=math.cos(a),math.sin(a),math.cos(b),math.sin(b)
        dx=self.options.get("X 比例",1.)
        dy=.76*self.options.get("纵深",1.)
        dz=.58*self.options.get("Z 比例",1.)
        scale=self.zoom*(h-84)/((abs(sa)*dx+ca*dy)*sb+dz*cb)
        wide=self.zoom*(w-126)/(ca*dx+abs(sa)*dy)
        def proj(x,d,z):
            x,d,z=(x-.5)*dx,(d-.5)*dy,(z-.5)*dz
            return w/2+wide*(ca*x+sa*d),h/2+scale*((sa*x-ca*d)*sb-z*cb)
        def point(*args):
            return C.QPointF(*proj(*args))
        ink=G.QColor("#c2d6e9" if self.dark else "#244664")
        grid=G.QColor("#384f67" if self.dark else "#cbd8e4")
        def label(pt,text,dx=0,dy=0):
            p.setPen(ink)
            p.drawText(C.QRectF(pt.x()+dx-60,pt.y()+dy-10,120,20),C.Qt.AlignCenter,str(text))
        for x in np.linspace(0,1,5):
            p.setPen(grid)
            p.drawLine(point(x,0,0),point(x,1,0))
            label(point(x,0,0),f"{self.xmin+x*(self.xmax-self.xmin):.4g}",0,13)
        label(point(.5,0,0),self.xname,0,31)
        for z in (0,.5,1):
            p.setPen(grid)
            p.drawLine(point(0,0,z),point(0,1,z))
            label(point(0,0,z),f"{z*self.peak:.3g}",-25,-5)
        p.setPen(grid)
        p.drawLine(point(0,0,0),point(0,0,1))
        p.setPen(ink)
        p.drawText(9,17,self.yname)
        p.drawText(w-76,h-8,"Variable")
        self.screen=[]
        stride=max(1,math.ceil((len(self.lines)-1)/max(1,int(scale*dy*sb*ca/18))))
        for i in reversed(range(len(self.lines))):
            v,x,y,xr,d,z=self.lines[i]
            p.setPen(grid)
            p.drawLine(point(0,d,0),point(1,d,0))
            if (len(self.lines)-1-i)%stride==0 or i==0:
                label(point(1,d,0),v,26,0)
            px,py=proj(xr,d,z)
            good=np.isfinite(py)
            self.screen.append((v,px,py,x,y))
            color=G.QColor(self.palette_map.map(float(d),mode="qcolor")) if hasattr(self,"palette_map") else G.QColor("#169889")
            edges=np.flatnonzero(np.diff(np.r_[False,good,False]))
            for start,stop in edges.reshape(-1,2):
                poly=G.QPolygonF([C.QPointF(u,t) for u,t in zip(px[start:stop],py[start:stop])])
                if stop-start==1:
                    p.setPen(G.QPen(color,4))
                    p.drawPoint(poly[0])
                    continue
                face=G.QPolygonF(poly)
                face.append(point(xr[stop-1],d,0))
                face.append(point(xr[start],d,0))
                wash=G.QColor(color)
                wash.setAlphaF(self.options.get("填充 %",16)/100)
                p.setPen(C.Qt.NoPen)
                p.setBrush(wash)
                p.drawPolygon(face)
                p.setPen(G.QPen(color,self.options.get("线宽",1.7)))
                p.drawPolyline(poly)

    def mousePressEvent(self,event):
        if event.button()==C.Qt.LeftButton:
            self.origin=event.position()

    def mouseReleaseEvent(self,event):
        self.origin=None

    def mouseDoubleClickEvent(self,event):
        self.reset()
        self.changed.emit()

    def wheelEvent(self,event):
        self.zoom=float(np.clip(self.zoom*1.12**(event.angleDelta().y()/120),.5,5))
        self.update()
        self.changed.emit()
        event.accept()

    def mouseMoveEvent(self,event):
        pos=event.position()
        if self.origin is not None and event.buttons() & C.Qt.LeftButton:
            delta=pos-self.origin
            self.origin=pos
            self.azimuth=float(np.clip(self.azimuth+delta.x()*.35,-68,68))
            self.elevation=float(np.clip(self.elevation+delta.y()*.3,6,83))
            self.update()
            self.changed.emit()
            return
        best=24**2
        message=""
        for v,u,t,x,y in self.screen:
            dist=(u-pos.x())**2+(t-pos.y())**2
            j=np.where(np.isfinite(dist),dist,np.inf).argmin()
            if dist[j]<best:
                best=dist[j]
                message=f"Variable {v}    {self.xname} {x[j]:.6g}    {self.yname} {y[j]:.6g}"
        self.moved.emit(message or "左键旋转 · 滚轮缩放 · 双击复位")
