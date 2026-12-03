CLASSES=('excellent','great','good','poor')
SHAPES={'q1_sp':(2,1,5,5),'q2_sp':(3,2,5,5),'q1_td':(2,1,49),'q2_td':(3,2,49),'qfc':(4,48),'b1':(2,),'b2':(3,),'bfc':(4,)}
LANE_BW8=tuple(12 if i in {5,6,9,10} else 11 if i in {1,2,4,7,8,11,13,14,20,23,33,34} else 10 if i in {0,3,12,15,17,19,21,22,24,26,29,30,32,35,37,38,44} else 9 if i in {16,18,25,27,28,31,36,39,41,43,45,47} else 8 for i in range(49))
