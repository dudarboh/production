Random:setSeed = on
Random:seed = 12345                ! always change this!!! 

Beams:idA = 11
Beams:idB = -11
Beams:eCM = 91.188                 ! CM energy of collision

! Hard process : t-channel gamma*/Z exchange
! Theta_min = 150 mrad  ->  pT = (Ecm/2)*sin(theta) = 45.594*sin(0.150)
WeakBosonExchange:ff2ff(t:gmZ) = on
PhaseSpace:pTHatMin = 6.81

! ISR/FSR are on by default.