Random:setSeed = on
Random:seed = 12345                ! always change this!!! 

Beams:idA = 11
Beams:idB = -11
Beams:eCM = 91.188                 ! CM energy of collision

! Hard process : e+e- -> gamma gamma at Ecm=91 GeV
! Theta_min = 150 mrad  ->  pT = (Ecm/2)*sin(theta) = 45.594*sin(0.150)
PromptPhoton:ffbar2gammagamma = on
PhaseSpace:pTHatMin = 6.81

! ISR/FSR are on by default.
