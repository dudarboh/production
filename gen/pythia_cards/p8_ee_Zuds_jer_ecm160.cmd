Random:setSeed = on
Random:seed = 12345                ! always change this!!! 

Beams:idA = 11
Beams:idB = -11
Beams:eCM = 160                    ! CM energy of collision

! Hard process : Z->qqbar
WeakSingleBoson:ffbar2gmZ = on
WeakZ0:gmZmode = 2                 ! pure Z0 only, drop photon + interference

23:onMode = off
23:onIfAny = 1 2 3
23:m0 = 160

! FSR is on by default
PDF:lepton      = off              ! no electron structure function (e+e- beams)
PartonLevel:ISR = off              ! no initial-state radiation
