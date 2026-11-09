import math
import random
import sys

import ROOT
from pyHepMC3 import HepMC3

SPECIES = [(11, -11), (13, -13), (22,), (211, -211), (321, -321), (2212, -2212), (2112, -2112), (130,)]
MASS = {11: 0.000511, 13: 0.10566, 22: 0.0, 211: 0.13957, 321: 0.49368, 2212: 0.93827, 2112: 0.93957, 130: 0.49761}
MOMENTUM_RANGE = (1.0, 30.0)
CONE_HALF_ANGLE = math.radians(20)
# axis +-12 deg and 20 deg cone keep theta > 58 deg: barrel only in CLD, ILD, IDEA, ALLEGRO, ALFA (k4geo)
CONE_AXIS_THETA_RANGE = (math.radians(78), math.radians(102))

output_file, number_of_events, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
random.seed(seed)
writer = HepMC3.WriterAscii(output_file)

for event_number in range(number_of_events):
    event = HepMC3.GenEvent(HepMC3.Units.GEV, HepMC3.Units.MM)
    event.set_event_number(event_number)
    cone_axis = ROOT.TVector3()
    cone_axis.SetMagThetaPhi(1, random.uniform(*CONE_AXIS_THETA_RANGE), random.uniform(-math.pi, math.pi))

    for _ in range(random.randint(2, 6)):
        pdg = random.choice(random.choice(SPECIES))
        momentum = ROOT.TVector3()
        momentum_magnitude = math.exp(random.uniform(*map(math.log, MOMENTUM_RANGE)))
        opening_angle = math.acos(random.uniform(math.cos(CONE_HALF_ANGLE), 1))
        momentum.SetMagThetaPhi(momentum_magnitude, opening_angle, random.uniform(-math.pi, math.pi))
        momentum.RotateUz(cone_axis)
        energy = math.hypot(momentum_magnitude, MASS[abs(pdg)])
        particle = HepMC3.GenParticle(HepMC3.FourVector(momentum.x(), momentum.y(), momentum.z(), energy), pdg, 1)
        particle.set_generated_mass(MASS[abs(pdg)])
        event.add_particle(particle)

    writer.write_event(event)

writer.close()
