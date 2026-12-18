# Called from test.py after the DVFS checks. Model sensor inputs and kernel objects.
def val(s):
 node,key=('/tmu@10060000/'+s).rsplit('/',1)
 v=props[node][key]
 assert len(v)==4
 return int.from_bytes(v,'big')
def series(key,n=5):
 return [val('throttle_table/throttle_tab_%d/%s'%(i,key)) for i in range(n)]
trips=series('temp')
assert trips==[95,96,97,98,99]
assert series('freq_max_cluster1')==[1704000,1300000,800000,800000,800000]
assert series('freq_max_cluster0')==[1500000,1400000,1200000,1000000,400000]
assert [val('trigger_level_table/trigger_level_%d/temp'%i) for i in range(8)]==trips+[100,105,115]
assert [val('trigger_level_table/trigger_level_%d/enable'%i) for i in range(8)]==[1,1,1,1,1,1,0,1]
assert [val(s) for s in ['threshold_falling','efuse_value','hotplug_out_threshold','hotplug_in_threshold','throttle_active_count','throttle_passive_count']]==[2,75,98,93,1,4]
assert int.from_bytes(props['/ipa_pdata']['tdp'],'big')==3500
assert raw[5984664:5984828]==bak[2048+5984664:2048+5984828]
assert raw[5984828:5992332]==bak[2048+5984828:2048+5992332]
print('PASS five CPU throttle rows and paired hardware trigger values, enable flags, hysteresis, upper triggers, IPA code and TDP')
assert [struct.unpack_from('<IQ',raw,18072792+16*j)[0] for j in range(25,30)]==list(range(25,30))
assert [struct.unpack_from('<Q',raw,18072800+16*j)[0] for j in range(25,30)]==[544,350,266,266,266]
for t in range(-40,161):
 state=run(5984576,stop=5984664,w20=t)[0]
 assert state==(1 if t<20 else 0 if t<95 else 2 if t<98 else 3 if t<100 else 4 if t<105 else 5 if t<110 else 6),(t,state)
assert run(5984568,stop=5984668,w20=-1,w0=777)[0]==777
assert dest(5984664)==5983644
print('PASS decoded GPU state selection from -40 through 160 C, missing-sensor bypass, 95/98/100/105/110 C and original GPU cap attributes')
# Exercise real driver trip callbacks with the parsed configuration and synthetic pointers.
tz=BASE+0x1c00000
zone=tz+2048
conf=zone+2048
out=conf+2048
g=BASE+25268224+1928
wr(g,zone);wr(zone+72,conf)
wr(conf+368,1,4);wr(conf+372,4,4)
for j,temp in enumerate(trips):
 wr(conf+32+j*4,temp*1,4)
 assert run(5975204,w1=j,x2=out)[0]==0 and rd(out)==temp*1000
 assert run(5975132,w1=j,x2=out)[0]==0 and rd(out,4)==int(j>0)
 for t in range(90000,101001,250):
  wr(tz+700,t,4)
  assert run(5975320,x0=tz,w1=j,x2=out)[0]==0 and rd(out,4)==(3 if t>=temp*1000 else 4)
print('PASS kernel trip callbacks and trends for both sides of each 95-99 C boundary with synthetic device structures')
# Exercise the compiled hotplug callback with a mocked call to cluster1_cores_hotplug.
cool=out+1024
drv=cool+1024
pdata=drv+1024
wr(zone+24,cool);wr(cool+664,cool+800);wr(conf+392,drv);wr(drv,pdata)
wr(pdata+316,val('hotplug_out_threshold'),4);wr(pdata+320,val('hotplug_in_threshold'),4)
assert dest(8817892)==dest(8817944)==6113944
ext[6113944]='hotplug_mock'
wr(g+8,0,1)
for t,expected in [(90,0),(95,0),(97,0),(98,1),(99,1),(95,1),(93,1),(92,0)]:
 wr(tz+700,t*1000,4)
 calls.clear()
 prev=rd(g+8,1)
 assert run(8817796,x0=tz)[0]==0 and rd(g+8,1)==expected
 assert [(c[0],c[1]) for c in calls]==([] if prev==expected else [('hotplug_mock',expected)])
print('PASS decoded thermal hotplug hysteresis, out at 98 C and back below 93 C with mocked hotplug function')
