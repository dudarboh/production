import math
import random
import sys

from pyHepMC3 import HepMC3

# ecor.gun with data_generation/guns/gun_log_dr/gun.cpp of the mlpf main branch: energy correction and PID training
PDG_CODES = [211, -211, 2212, -2212, 11, -11, 11, -11, 13, -13, 13, -13, 130, 130, 2112, -2112, 22, 22, 22, 22]
MASS = {11: 0.000511, 13: 0.10566, 22: 0.0, 211: 0.13957, 2212: 0.93827, 2112: 0.93957, 130: 0.49761}
NUMBER_OF_PARTICLES = 10
AXIS_THETA_RANGE = (math.radians(62.5), math.radians(117.5))
MOMENTUM_RANGE = (0.5, 50.0)
DELTA_R = 0.8

output_file, number_of_events, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
random.seed(seed)
writer = HepMC3.WriterAscii(output_file)
log_momentum_range = [math.log(momentum) for momentum in MOMENTUM_RANGE]

for event_number in range(number_of_events):
    event = HepMC3.GenEvent(HepMC3.Units.GEV, HepMC3.Units.MM)
    event.set_event_number(event_number)
    axis_theta = random.uniform(*AXIS_THETA_RANGE)
    axis_phi = random.uniform(-math.pi, math.pi)

    for _ in range(NUMBER_OF_PARTICLES):
        pdg = random.choice(PDG_CODES)
        while True:
            delta_theta = random.uniform(-DELTA_R, DELTA_R)
            delta_phi = random.uniform(-DELTA_R, DELTA_R)
            if math.hypot(delta_theta, delta_phi) <= DELTA_R:
                break
        theta = axis_theta + delta_theta
        phi = axis_phi + delta_phi
        momentum = math.exp(random.uniform(*log_momentum_range))
        px = momentum * math.sin(theta) * math.cos(phi)
        py = momentum * math.sin(theta) * math.sin(phi)
        pz = momentum * math.cos(theta)
        energy = math.hypot(momentum, MASS[abs(pdg)])
        particle = HepMC3.GenParticle(HepMC3.FourVector(px, py, pz, energy), pdg, 1)
        particle.set_generated_mass(MASS[abs(pdg)])
        event.add_particle(particle)

    writer.write_event(event)

writer.close()
