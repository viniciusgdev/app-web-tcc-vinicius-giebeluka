#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Fri Sep  2 08:52:38 2022

@author: um
"""
import os, sys, subprocess
import glob
cwd = os.getcwd()
sys.path.append(cwd+'/utils')
from selafin_io_pp import ppSELAFIN
from datetime import datetime, timedelta
import matplotlib.pyplot as plt
import matplotlib.tri as mtri
from matplotlib.path import Path
from pyproj import Proj, transform
import cartopy.crs as ccrs
import cartopy.io.img_tiles as cimgt
from cartopy.mpl.gridliner import LATITUDE_FORMATTER, LONGITUDE_FORMATTER
from scipy.interpolate import griddata
import pandas as pd
import numpy as np
import warnings
warnings.simplefilter('ignore')
import imageio
#
modeldir = '/modelling'
datadir = '/DataBase'

#
datetxt = pd.read_csv(cwd+modeldir+'/datetime.txt', names = ['data'])
datamod = datetxt['data'][0]
datadir_sub = cwd+datadir+'/'+datamod
datefig = (datetime.strptime(datamod, '%Y-%m-%d'))+timedelta(days=1)
saidamodelo = ['2d_res.slf', '3d_res.slf', 'area.dat', 'interp.dat',
               'M1.dat', 'spill.dat', 'xyz.dat']
#
subprocess.call('chmod 777 '+cwd, shell = True)
subprocess.call('mkdir -p '+datadir_sub+'/fig_out', shell=True)
for f, file in enumerate(saidamodelo):
    subprocess.call('mv '+cwd+modeldir+'/'+file+' '+datadir_sub+'/', shell = True)

ts_i,tS_i, hs_i = 960, 960*90,24         #tempos em que começa a analise (time step, segundos, horas)
ts_f,tS_f, hs_f = 1920,1920*90,48        #tempos em que termina a analise (time step, segundos, horas)
proc_time = np.arange(hs_i, hs_f, 1)     #lista de horas do derrame simuladas 
saving_time = 40                         #saving time of telemac
vi = 1                                   #volume de oleo derramado
volp = 0.05                              #volume da particula
npart = 12345                            #numero de particulas
step=(ts_f-ts_i)/saving_time;

# trabalha na pasta do database
os.chdir(datadir_sub)
# ~~~~~plot~2d_res.slf
#
#~~~ pega coordenadas geográficas
#~recebendo informações do slf
meshfile_deg = cwd+'/utils/MalhaPguaFull_WGS.slf'
slf = ppSELAFIN(meshfile_deg)
slf.readHeader()
NELEM, NPOIN, NDP, IKLE_deg, IPOBO, xm_deg, ym_deg = slf.getMesh()
IKLE_deg[:,:] = IKLE_deg[:,:] - 1
triang = mtri.Triangulation(xm_deg,ym_deg,IKLE_deg)

#~pega resultados do 2d_res
#~recebendo informações do slf
meshfile = datadir_sub+'/2d_res.slf'
slf = ppSELAFIN(meshfile)
slf.readHeader()
slf.readTimes()

times = slf.getTimes()
variables = slf.getVarNames()
units = slf.getVarUnits()

NELEM, NPOIN, NDP, IKLE, IPOBO, xm, ym = slf.getMesh()
IKLE[:,:] = IKLE[:,:] - 1
#triang_utm = mtri.Triangulation(xm,ym,IKLE)

##~~~~~Começo do Processamento
#~~~def(facilita mapa)
def make_map(projection=ccrs.PlateCarree()):
    fig, ax = plt.subplots(figsize=(14,12),
                           subplot_kw=dict(projection=projection))
    gl = ax.gridlines(draw_labels=True)
    gl.xlabels_top = gl.ylabels_right = False
    gl.xformatter = LONGITUDE_FORMATTER
    gl.yformatter = LATITUDE_FORMATTER
    return fig, ax

#~~interpola menor densidade de pontos no derrame
extent_img = [-48.56, -48.52, -25.51, -25.49]

xreg = np.linspace(extent_img[0], extent_img[1],10)
yreg = np.linspace(extent_img[2], extent_img[3],6)
[X,Y] = np.meshgrid(xreg,yreg)
'''
#~~mascara terra (não ta dando boa)
X, Y = X.flatten(), Y.flatten()
points = np.vstack((X,Y)).T 
cs = ['costa', 'Costa']
for c,costa in enumerate(cs):    
    with open(cwd+modeldir+f'/{costa}') as f:
        lines = f.readlines()
    globals()[f'poli{c}'] = [tuple(map(float, line.split(","))) for line in lines]

p0,p1 = Path(poli0), Path(poli1)
p0,p1 = p0.contains_points(points), p1.contains_points(points)
p0_msk, p1_msk = p0.reshape(len(xreg),len(yreg)), p1.reshape(len(xreg),len(yreg))
[Xmsk,Ymsk] = np.ma.array([X,Y], mask = (p0_msk, p1_msk))
'''
#~~~~ infos óleo
#~dispersão: localização das partículas livres
xyz = np.array(pd.read_csv(datadir_sub+'/xyz.dat', delim_whitespace = True))
x, y, z = xyz[:,0], xyz[:,1], xyz[:,2]

#~vazamento: quantidade de óleo ainda em dispersão
spill = np.array(pd.read_csv(datadir_sub+'/spill.dat', delim_whitespace = True))
d = np.diff(spill[:,1])
[t] = np.where(d == 0) #~condiciona plot para x tempos após a pausa de dispersão 
t = [8,8,8]
#~~ utm2deg
inProj = Proj(init = 'epsg:31976')
outProj = Proj(init = 'epsg:4326') 
xt, yt = transform(inProj, outProj, x, y)

i=0
while i < t[2]:
    st,stt = npart*i, npart*(i+1) ## tempo para os arquivos do óleo        .dat
    mtime = proc_time[i]          ## tempo para os arquivos hidrodinâmicos .slf
    datetitle = datefig+timedelta(hours = (i))
    
    #~Definindo as variáveis
    slf.readVariables(mtime)
    results_slf = slf.getVarValues()
    #~Nomeando
    bottom = results_slf[3]
    elev = results_slf[2]
    u = results_slf[0]
    v = results_slf[1]
    int_cur = np.sqrt((u**2)+(v**2))
    wu = results_slf[4]
    wv = results_slf[5]
    #
    #~~ interpolando para malha mais espaçada
    u_rs, v_rs = griddata((xm_deg, ym_deg), u, (X, Y), method = 'cubic'), griddata((xm_deg, ym_deg), v, (X, Y), method = 'cubic')
    wu_rs, wv_rs = griddata((xm_deg, ym_deg), wu, (X, Y), method = 'cubic'), griddata((xm_deg, ym_deg), wv, (X, Y), method = 'cubic')
    # buscar alternativa para mascarar a terra msk = np.nan

    ##~~~~~~OLEO
    request = cimgt.Stamen('terrain-background')
    fig,ax = make_map()
    ax.set_extent([-48.56, -48.52, -25.51, -25.49])
    ax.add_image(request,8)
    im = ax.tricontourf(triang, int_cur, levels = (np.arange(0,0.6,0.05)))
    wnd = plt.quiver(X,Y, wu_rs, wv_rs, color = 'red', width = 0.0048)
    cur = plt.streamplot(X,Y, u_rs, v_rs, color = 'white', density = 0.35, arrowsize=3)
    im_m = ax.scatter(xt[npart+st:npart+stt], yt[npart+st:npart+stt], 
                      color='yellow', s=0.01, transform=ccrs.PlateCarree())
    cax = fig.add_axes([ax.get_position().x1+0.01,
                        ax.get_position().y0,0.02,
                        ax.get_position().height])
    cbar = plt.colorbar(im,cax=cax)
    cbar.set_label(label='intensidade da velocidade da corrente (m/s)',
                   verticalalignment = 'baseline', rotation=270, size=18)
    ax.set_title(f'{datetitle}', size = 24)
    print(i)
    plt.savefig(datadir_sub+f'/fig_out/{i}_vec.png', bbox_inches = 'tight', dpi=100)
    i+=1

filenames = sorted(glob.glob(f'{datadir_sub}/fig_out/*.png')[:])
images = []
for filename in filenames:
    images.append(imageio.imread(filename))
imageio.mimsave(datadir_sub+'/fig_out/VEC.gif', images, duration = 1)

'''
#~~~~Plota só óleo
#request = cimgt.GoogleTiles(style = 'satellite')
srequest = cimgt.StamenTerrain()
i=0
while i <= 5:
    st,stt = npart*i, npart*(i+1)
    fig, ax = make_map(projection = request.crs)
    ax.set_extent([-48.56, -48.52, -25.51, -25.49])
    ax.add_image(request,13)
    im = ax.scatter(xt[npart+st:npart+stt],yt[npart+st:npart+stt],
                    color='black', s=0.001, transform=ccrs.PlateCarree())    
    i+=1
'''
'''
#~~~~Plota só var
request = cimgt.StamenTerrain()
fig,ax = make_map()
ax.set_extent([-48.56, -48.52, -25.51, -25.49])
ax.add_image(request,8)
im = ax.tricontourf(triang, int_cur, levels = (np.arange(0,0.6,0.05)))
im_m = ax.scatter(xt[npart:npart*2],yt[npart:npart*2],
                color='black', s=0.001, transform=ccrs.PlateCarree())
cbar = plt.colorbar(im)
cbar.set_label('int corrente', rotation = 270, verticalalignment='baseline')
cbar.set_label(label='intensidade da velocidade da corrente (m/s)')
'''