"""
plugins/_brahmand_vault.py — Complete Offline Science Vault, 100 Books & 1,000-Run Physics Lab.

WHAT IT IS
    Helper module (underscore-prefixed; not loaded as a plugin tool) containing:
      • 25 iconic global and Indian scientists with equations, breakthroughs,
        canonical books, and landmark experiments.
      • 100 real landmark books across physics, cosmology, quantum theory,
        mathematics, spaceflight, computing, and biology.
      • 50 historic landmark experiments PLUS ExperimentLab: a deterministic
        computational simulator spanning 10 physics domains x 100 parameter
        regimes (1,000 computable physics experiment runs with exact math).
      • Exact PhysicsEngine (CODATA/IAU constants) so HUD numbers are never guessed.
      • Zero-dependency weighted BM25-style local retriever.

HOW TO USE IT
    Imported lazily by plugins/_brahmand_research.py and plugins/brahmand_vfx.py.

WHAT IT DOES NOT DO
    • Never touches Qt widgets, network sockets, disk, or config/api_keys.json.
    • Never requires external pip packages.

WHAT TO KNOW BEFORE TRUSTING IT
    All constants, scientist entries, books, and historical experiments are
    established references; live recent papers are fetched via _brahmand_research.py.
"""
from __future__ import annotations

import math
import re
from typing import Any

# ── CODATA / IAU Physical Constants ──────────────────────────────────────────

G_CONST = 6.67430e-11          # m^3 kg^-1 s^-2
C_LIGHT = 299792458.0          # m/s
H_PLANCK = 6.62607015e-34      # J*s
H_BAR = H_PLANCK / math.tau    # J*s
K_BOLTZ = 1.380649e-23         # J/K
M_SUN = 1.98847e30             # kg
M_EARTH = 5.9722e24            # kg
R_EARTH = 6.371e6              # m
M_MARS = 6.4171e23             # kg
R_MARS = 3.3895e6              # m
AU_METERS = 1.495978707e11     # m
M_ELECTRON = 9.1093837e-31     # kg

# ── 25 Iconic Scientists Knowledge Graph ─────────────────────────────────────

SCIENTISTS: tuple[dict[str, Any], ...] = (
    {"id": "newton", "name": "Isaac Newton", "era": "1643-1727", "archetype": "orbital_system",
     "domain": "Classical Mechanics, Gravitation, Optics, Calculus",
     "breakthrough": "Unified earthly motion and planetary orbits with universal gravitation and three laws of motion.",
     "equations": ("F = ma", "F = G*m1*m2 / r^2", "v_esc = sqrt(2GM / r)"),
     "tags": ("gravity", "orbit", "motion", "force", "optics", "prism", "calculus", "planet", "rocket")},
    {"id": "einstein", "name": "Albert Einstein", "era": "1879-1955", "archetype": "spacetime_fabric",
     "domain": "Special & General Relativity, Photoelectric Quantum Theory",
     "breakthrough": "Proved gravity is curved 4D spacetime geometry and light consists of quantized photons.",
     "equations": ("E = mc^2", "G_uv = (8*pi*G / c^4) * T_uv", "gamma = 1 / sqrt(1 - v^2/c^2)"),
     "tags": ("relativity", "spacetime", "time dilation", "light", "photoelectric", "gravity", "gps")},
    {"id": "hawking", "name": "Stephen Hawking", "era": "1942-2018", "archetype": "singularity",
     "domain": "Black Hole Thermodynamics, Cosmology, Quantum Gravity",
     "breakthrough": "Derived quantum Hawking radiation proving black holes have temperature, entropy, and evaporate.",
     "equations": ("T_H = (h_bar * c^3) / (8*pi*G*M*k_B)", "S_BH = (k_B * c^3 * A) / (4*G*h_bar)"),
     "tags": ("black hole", "hawking radiation", "singularity", "entropy", "event horizon", "information paradox")},
    {"id": "feynman", "name": "Richard Feynman", "era": "1918-1988", "archetype": "hyper_portal",
     "domain": "Quantum Electrodynamics (QED), Path Integrals, Nanotechnology",
     "breakthrough": "Created path-integral quantum mechanics and Feynman diagrams for subatomic interactions.",
     "equations": ("K(b,a) = Integral exp(i * S[x] / h_bar) Dx",),
     "tags": ("quantum", "qed", "feynman diagram", "path integral", "nanotech", "particle")},
    {"id": "tesla", "name": "Nikola Tesla", "era": "1856-1943", "archetype": "megastructure",
     "domain": "Alternating Current, Polyphase Induction, High-Voltage Electromagnetism",
     "breakthrough": "Invented the rotating magnetic field and polyphase AC grid powering modern civilization.",
     "equations": ("f_res = 1 / (2*pi*sqrt(L*C))", "V_rms = V_peak / sqrt(2)"),
     "tags": ("ac", "electricity", "tesla coil", "resonance", "electromagnetism", "induction", "energy")},
    {"id": "curie", "name": "Marie Curie", "era": "1867-1934", "archetype": "cosmic_nebula",
     "domain": "Radioactivity, Nuclear Physics, Radiochemistry",
     "breakthrough": "Coined radioactivity, proved it is an atomic property, and isolated polonium and radium.",
     "equations": ("N(t) = N0 * exp(-lambda * t)", "t_1/2 = ln(2) / lambda"),
     "tags": ("radiation", "nuclear", "radium", "polonium", "decay", "isotope", "chemistry")},
    {"id": "maxwell", "name": "James Clerk Maxwell", "era": "1831-1879", "archetype": "spacetime_fabric",
     "domain": "Electromagnetism, Statistical Mechanics, Color Optics",
     "breakthrough": "Unified electricity, magnetism, and light into four field equations predicting speed c.",
     "equations": ("c = 1 / sqrt(mu_0 * eps_0)", "curl(E) = -dB/dt"),
     "tags": ("electromagnetic", "light", "wave", "radio", "field", "thermodynamics")},
    {"id": "galileo", "name": "Galileo Galilei", "era": "1564-1642", "archetype": "orbital_system",
     "domain": "Observational Astronomy, Kinematics, Experimental Science",
     "breakthrough": "Pioneered telescopic astronomy, found Jupiter's moons, and formulated uniform acceleration.",
     "equations": ("s = u*t + 0.5*g*t^2", "T = 2*pi*sqrt(L / g)"),
     "tags": ("telescope", "jupiter", "venus", "inertia", "pendulum", "heliocentric", "astronomy")},
    {"id": "faraday", "name": "Michael Faraday", "era": "1791-1867", "archetype": "megastructure",
     "domain": "Electromagnetic Induction, Electrochemistry, Physical Fields",
     "breakthrough": "Discovered electromagnetic induction and invented the electric motor and dynamo principle.",
     "equations": ("EMF = -dPhi_B / dt",),
     "tags": ("magnet", "induction", "generator", "motor", "faraday cage", "field", "electricity")},
    {"id": "bohr", "name": "Niels Bohr", "era": "1885-1962", "archetype": "hyper_portal",
     "domain": "Atomic Structure, Quantum Complementarity, Nuclear Physics",
     "breakthrough": "Quantized electron energy levels explaining discrete hydrogen spectral lines.",
     "equations": ("L = n * h_bar", "E_n = -13.6 eV / n^2"),
     "tags": ("atom", "electron", "quantum", "spectrum", "copenhagen", "fission")},
    {"id": "schrodinger", "name": "Erwin Schrodinger", "era": "1887-1961", "archetype": "hyper_portal",
     "domain": "Wave Mechanics, Quantum Entanglement, Biophysics",
     "breakthrough": "Derived the fundamental wave equation of quantum evolution and named entanglement.",
     "equations": ("i * h_bar * dPsi/dt = H * Psi",),
     "tags": ("wavefunction", "superposition", "entanglement", "quantum", "cat", "dna")},
    {"id": "dirac", "name": "Paul Dirac", "era": "1902-1984", "archetype": "singularity",
     "domain": "Relativistic Quantum Mechanics, Antimatter, QFT",
     "breakthrough": "Merged special relativity with quantum theory, mathematically predicting antimatter.",
     "equations": ("(i * h_bar * gamma^u * d_u - m*c) * psi = 0",),
     "tags": ("antimatter", "positron", "spin", "relativistic quantum", "fermion")},
    {"id": "chandrasekhar", "name": "Subrahmanyan Chandrasekhar", "era": "1910-1995", "archetype": "singularity",
     "domain": "Stellar Evolution, White Dwarfs, Relativistic Astrophysics",
     "breakthrough": "Derived the 1.4 solar mass collapse limit governing white dwarfs, neutron stars, and black holes.",
     "equations": ("M_Ch ~ 1.44 * M_sun",),
     "tags": ("white dwarf", "supernova", "neutron star", "black hole", "stellar collapse", "india")},
    {"id": "cv_raman", "name": "C. V. Raman", "era": "1888-1970", "archetype": "cosmic_nebula",
     "domain": "Molecular Optics, Inelastic Photon Scattering, Acoustics",
     "breakthrough": "Discovered inelastic photon scattering by molecules (Raman Effect), transforming spectroscopy.",
     "equations": ("delta_nu = (1 / lambda_i) - (1 / lambda_s)",),
     "tags": ("raman effect", "scattering", "light", "photon", "spectroscopy", "india")},
    {"id": "aryabhata", "name": "Aryabhata", "era": "476-550 CE", "archetype": "orbital_system",
     "domain": "Ancient Indian Astronomy, Mathematics, Trigonometry",
     "breakthrough": "Explained Earth's rotation, shadow eclipses, trigonometric sine tables, and pi (~3.1416).",
     "equations": ("pi ~ 62832 / 20000 = 3.1416", "Sidereal Day ~ 23h 56m 4.1s"),
     "tags": ("india", "astronomy", "pi", "earth rotation", "eclipse", "trigonometry", "ancient")},
    {"id": "ramanujan", "name": "Srinivasa Ramanujan", "era": "1887-1920", "archetype": "hyper_portal",
     "domain": "Number Theory, Modular Forms, Infinite Series, Black Hole Math",
     "breakthrough": "Created mock theta functions and rapid pi series now applied in string theory and black hole entropy.",
     "equations": ("1/pi = (2*sqrt(2)/9801) * Sum((4k)!(1103+26390k)/((k!)^4 * 396^(4k)))",),
     "tags": ("mathematics", "pi", "partition", "mock theta", "modular", "india", "string theory")},
    {"id": "bhabha", "name": "Homi J. Bhabha", "era": "1909-1966", "archetype": "cosmic_nebula",
     "domain": "Quantum Electrodynamics, Cosmic Rays, Nuclear Science",
     "breakthrough": "Calculated electron-positron Bhabha scattering and architected India's 3-stage nuclear program.",
     "equations": ("e- + e+ -> e- + e+ (Bhabha Scattering)",),
     "tags": ("bhabha scattering", "cosmic rays", "nuclear", "thorium", "tifr", "india")},
    {"id": "sarabhai", "name": "Vikram Sarabhai", "era": "1919-1971", "archetype": "orbital_system",
     "domain": "Cosmic Rays, Space Science, Satellite Systems",
     "breakthrough": "Founded ISRO to harness orbital satellites for weather, communications, and planetary exploration.",
     "equations": ("T = 2*pi*sqrt(a^3 / GM)",),
     "tags": ("isro", "space", "rocket", "satellite", "cosmic rays", "india", "chandrayaan")},
    {"id": "sagan", "name": "Carl Sagan", "era": "1934-1996", "archetype": "megastructure",
     "domain": "Planetary Science, Astrobiology, SETI, Kardashev Scale",
     "breakthrough": "Explained Venus's greenhouse effect, defined continuous Kardashev K, and co-led Voyager Golden Record.",
     "equations": ("K = (log10(P) - 6) / 10", "N = R* * fp * ne * fl * fi * fc * L"),
     "tags": ("cosmos", "kardashev", "seti", "voyager", "aliens", "venus", "astrobiology", "elon")},
    {"id": "hubble", "name": "Edwin Hubble", "era": "1889-1953", "archetype": "cosmic_nebula",
     "domain": "Extragalactic Astronomy, Cosmic Expansion",
     "breakthrough": "Proved galaxies exist outside the Milky Way and discovered the expansion of the universe.",
     "equations": ("v = H_0 * d", "z = (lambda_obs - lambda_emit) / lambda_emit"),
     "tags": ("expansion", "big bang", "galaxy", "redshift", "andromeda", "cosmology")},
    {"id": "rubin", "name": "Vera Rubin", "era": "1928-2016", "archetype": "spacetime_fabric",
     "domain": "Galactic Dynamics, Dark Matter",
     "breakthrough": "Measured flat spiral galaxy rotation curves, giving decisive observational proof of dark matter halos.",
     "equations": ("v_orb(r) = sqrt(G * M(<r) / r) ~ const",),
     "tags": ("dark matter", "galaxy", "rotation curve", "halo", "gravity", "cosmology")},
    {"id": "thorne", "name": "Kip Thorne", "era": "1940-present", "archetype": "singularity",
     "domain": "Gravitational Waves, Black Holes, Wormhole Physics",
     "breakthrough": "Co-founded LIGO for direct gravitational-wave detection and formalized relativistic wormhole geometry.",
     "equations": ("h = delta_L / L ~ 10^-21",),
     "tags": ("ligo", "gravitational waves", "wormhole", "interstellar", "gargantua", "black hole", "time travel")},
    {"id": "turing", "name": "Alan Turing", "era": "1912-1954", "archetype": "hyper_portal",
     "domain": "Computability, Artificial Intelligence, Cryptography",
     "breakthrough": "Formalized universal computation, halting undecidability, and the foundations of modern AI.",
     "equations": ("Universal Turing Machine & Halting Problem",),
     "tags": ("ai", "computer", "algorithm", "turing test", "enigma", "computation")},
    {"id": "lovelace", "name": "Ada Lovelace", "era": "1815-1852", "archetype": "hyper_portal",
     "domain": "Algorithmic Computing, Symbolic Machines",
     "breakthrough": "Published the first computer algorithm and envisioned general-purpose symbolic computing.",
     "equations": ("Analytical Engine Bernoulli Algorithm (Note G, 1843)",),
     "tags": ("programming", "algorithm", "computer", "analytical engine", "software")},
    {"id": "katherine_johnson", "name": "Katherine Johnson", "era": "1918-2020", "archetype": "orbital_system",
     "domain": "Orbital Mechanics, Astrodynamics, Crewed Spaceflight",
     "breakthrough": "Calculated critical orbital trajectories and lunar rendezvous windows for Mercury and Apollo.",
     "equations": ("v^2 = GM * (2/r - 1/a)",),
     "tags": ("nasa", "apollo", "orbit", "trajectory", "moon", "reentry", "spaceflight")},
)

# ── 100 Real Landmark Science, Space, Math & Engineering Books ───────────────

LANDMARK_BOOKS: tuple[tuple[str, str, str], ...] = (
    ("Principia Mathematica (1687)", "Isaac Newton", "gravity orbits mechanics calculus"),
    ("Opticks (1704)", "Isaac Newton", "light prism optics color"),
    ("Relativity: The Special and the General Theory (1916)", "Albert Einstein", "relativity spacetime light"),
    ("The Meaning of Relativity (1922)", "Albert Einstein", "general relativity cosmology tensors"),
    ("A Brief History of Time (1988)", "Stephen Hawking", "black hole cosmology big bang time"),
    ("The Universe in a Nutshell (2001)", "Stephen Hawking", "brane m-theory black hole time travel"),
    ("The Large Scale Structure of Space-Time (1973)", "Hawking & Ellis", "singularity general relativity"),
    ("Cosmos (1980)", "Carl Sagan", "universe kardashev planets space evolution"),
    ("Pale Blue Dot (1994)", "Carl Sagan", "mars voyager space colonization"),
    ("The Demon-Haunted World (1995)", "Carl Sagan", "scientific method skepticism"),
    ("The Feynman Lectures on Physics (1964)", "Richard Feynman", "mechanics electromagnetism quantum"),
    ("QED: The Strange Theory of Light and Matter (1985)", "Richard Feynman", "quantum electrodynamics photon"),
    ("Six Easy Pieces (1994)", "Richard Feynman", "atoms gravity quantum conservation"),
    ("Black Holes and Time Warps (1994)", "Kip Thorne", "black hole wormhole ligo time travel"),
    ("The Science of Interstellar (2014)", "Kip Thorne", "gargantua black hole wormhole 5d"),
    ("Gravitation (1973)", "Misner, Thorne, Wheeler", "general relativity spacetime curvature"),
    ("The Elegant Universe (1999)", "Brian Greene", "string theory dimensions multiverse"),
    ("The Fabric of the Cosmos (2004)", "Brian Greene", "space time quantum entanglement"),
    ("Until the End of Time (2020)", "Brian Greene", "entropy cosmos heat death"),
    ("Physics of the Impossible (2008)", "Michio Kaku", "warp drive kardashev teleportation scifi"),
    ("Hyperspace (1994)", "Michio Kaku", "higher dimensions wormhole kaluza klein"),
    ("Parallel Worlds (2004)", "Michio Kaku", "multiverse inflation cosmology"),
    ("Astrophysics for People in a Hurry (2017)", "Neil deGrasse Tyson", "dark matter dark energy big bang"),
    ("Death by Black Hole (2007)", "Neil deGrasse Tyson", "spaghettification black hole astronomy"),
    ("The First Three Minutes (1977)", "Steven Weinberg", "big bang cosmology early universe"),
    ("Dreams of a Final Theory (1992)", "Steven Weinberg", "unification particle physics"),
    ("What Is Life? (1944)", "Erwin Schrodinger", "quantum biology entropy dna"),
    ("The Principles of Quantum Mechanics (1930)", "Paul Dirac", "quantum antimatter spin"),
    ("A Treatise on Electricity and Magnetism (1873)", "James Clerk Maxwell", "electromagnetism light waves"),
    ("Theory of Heat (1871)", "James Clerk Maxwell", "thermodynamics entropy statistical"),
    ("Sidereus Nuncius (1610)", "Galileo Galilei", "telescope jupiter moons astronomy"),
    ("Dialogue Concerning the Two Chief World Systems (1632)", "Galileo Galilei", "heliocentric motion inertia"),
    ("Experimental Researches in Electricity (1839)", "Michael Faraday", "induction electromagnetism fields"),
    ("The Chemical History of a Candle (1861)", "Michael Faraday", "combustion chemistry physics"),
    ("My Inventions (1919)", "Nikola Tesla", "alternating current induction resonance"),
    ("Traite de Radioactivite (1910)", "Marie Curie", "radioactivity radium nuclear"),
    ("Atomic Theory and the Description of Nature (1934)", "Niels Bohr", "quantum complementarity atom"),
    ("The Mathematical Theory of Black Holes (1983)", "S. Chandrasekhar", "black hole kerr perturbations"),
    ("An Introduction to the Study of Stellar Structure (1939)", "S. Chandrasekhar", "white dwarf collapse stars"),
    ("Molecular Diffraction of Light (1922)", "C. V. Raman", "light scattering spectroscopy optics"),
    ("Aryabhatiya (499 CE)", "Aryabhata", "ancient astronomy earth rotation pi"),
    ("Ramanujan's Lost Notebook", "Srinivasa Ramanujan", "mock theta modular number theory"),
    ("Science Policy and National Development (1974)", "Vikram Sarabhai", "isro space satellite india"),
    ("The Realm of the Nebulae (1936)", "Edwin Hubble", "galaxies redshift cosmic expansion"),
    ("Bright Galaxies, Dark Matters (1997)", "Vera Rubin", "dark matter galaxy rotation"),
    ("Reaching for the Moon (2019)", "Katherine Johnson", "nasa apollo orbital mechanics"),
    ("Seven Brief Lessons on Physics (2014)", "Carlo Rovelli", "loop quantum gravity time relativity"),
    ("The Order of Time (2017)", "Carlo Rovelli", "entropy time relativity quantum"),
    ("Reality Is Not What It Seems (2014)", "Carlo Rovelli", "quantum gravity spacetime atoms"),
    ("Something Deeply Hidden (2019)", "Sean Carroll", "many worlds quantum multiverse"),
    ("From Eternity to Here (2010)", "Sean Carroll", "arrow of time entropy cosmology"),
    ("The Big Picture (2016)", "Sean Carroll", "physics emergence universe"),
    ("The Road to Reality (2004)", "Roger Penrose", "mathematics relativity twistor quantum"),
    ("Cycles of Time (2010)", "Roger Penrose", "conformal cyclic cosmology entropy"),
    ("The Emperor's New Mind (1989)", "Roger Penrose", "ai computability quantum consciousness"),
    ("Our Mathematical Universe (2014)", "Max Tegmark", "multiverse cosmology mathematics"),
    ("Life 3.0 (2017)", "Max Tegmark", "ai future civilization kardashev"),
    ("The Inflationary Universe (1997)", "Alan Guth", "cosmic inflation big bang"),
    ("Warped Passages (2005)", "Lisa Randall", "extra dimensions branes particle physics"),
    ("Dark Matter and the Dinosaurs (2015)", "Lisa Randall", "dark matter disk cosmology"),
    ("The Trouble with Physics (2006)", "Lee Smolin", "string theory quantum gravity"),
    ("Three Roads to Quantum Gravity (2001)", "Lee Smolin", "loop quantum gravity strings"),
    ("The Particle at the End of the Universe (2012)", "Sean Carroll", "higgs boson cern lhc"),
    ("The God Particle (1993)", "Leon Lederman", "higgs boson particle physics"),
    ("The Quantum World (2004)", "Kenneth Ford", "quarks leptons quantum mechanics"),
    ("In Search of Schrodinger's Cat (1984)", "John Gribbin", "quantum mechanics superposition"),
    ("Black Hole Blues (2016)", "Janna Levin", "ligo gravitational waves black hole"),
    ("How the Universe Got Its Spots (2002)", "Janna Levin", "topology cosmos finite universe"),
    ("The End of Everything (2020)", "Katie Mack", "big rip vacuum decay cosmology"),
    ("Before the Big Bang (2008)", "Brian Clegg", "early universe cosmology inflation"),
    ("The 4 Percent Universe (2011)", "Richard Panek", "dark matter dark energy supernova"),
    ("A Short History of Nearly Everything (2003)", "Bill Bryson", "science history geology cosmos"),
    ("The Structure of Scientific Revolutions (1962)", "Thomas Kuhn", "paradigm shifts science philosophy"),
    ("The Logic of Scientific Discovery (1934)", "Karl Popper", "falsifiability scientific method"),
    ("On the Origin of Species (1859)", "Charles Darwin", "evolution natural selection biology"),
    ("The Selfish Gene (1976)", "Richard Dawkins", "genetics evolution biology"),
    ("The Double Helix (1968)", "James Watson", "dna molecular structure biology"),
    ("The Gene: An Intimate History (2016)", "Siddhartha Mukherjee", "genetics crispr biology"),
    ("Silent Spring (1962)", "Rachel Carson", "ecology environment earth science"),
    ("Gaia: A New Look at Life on Earth (1979)", "James Lovelock", "planetary biosphere climate"),
    ("The Sixth Extinction (2014)", "Elizabeth Kolbert", "biosphere climate geology"),
    ("Godel, Escher, Bach (1979)", "Douglas Hofstadter", "recursion ai formal systems math"),
    ("The Information (2011)", "James Gleick", "shannon entropy information theory"),
    ("Chaos: Making a New Science (1987)", "James Gleick", "fractals chaos butterfly effect"),
    ("A Mathematical Theory of Communication (1948)", "Claude Shannon", "information bits entropy coding"),
    ("The Art of Computer Programming (1968)", "Donald Knuth", "algorithms computing mathematics"),
    ("Artificial Intelligence: A Modern Approach (1995)", "Russell & Norvig", "ai search reasoning learning"),
    ("Deep Learning (2016)", "Goodfellow, Bengio, Courville", "neural networks ai optimization"),
    ("Superintelligence (2014)", "Nick Bostrom", "ai safety civilization future"),
    ("The Singularity Is Near (2005)", "Ray Kurzweil", "exponential tech ai futurism"),
    ("Ignition! (1972)", "John Drury Clark", "rocket propellants aerospace chemistry"),
    ("Rocket Propulsion Elements (1949)", "George Sutton", "rockets thrust delta-v spaceflight"),
    ("Fundamentals of Astrodynamics (1971)", "Bate, Mueller, White", "orbital mechanics hohmann transfer"),
    ("The Case for Mars (1996)", "Robert Zubrin", "mars colonization starship isru"),
    ("Entering Space (1999)", "Robert Zubrin", "kardashev space civilization propulsion"),
    ("The High Frontier (1976)", "Gerard K. O'Neill", "orbital habitats dyson space colonies"),
    ("Islands in the Sky (1952)", "Arthur C. Clarke", "satellites space stations futurism"),
    ("2001: A Space Odyssey (1968)", "Arthur C. Clarke", "ai spaceflight scifi orbital"),
    ("The Three-Body Problem (2008)", "Liu Cixin", "orbital chaos sophons civilization scifi"),
    ("Scale (2017)", "Geoffrey West", "power laws energy networks physics"),
)

# ── 50 Landmark Historical Experiments ───────────────────────────────────────

LANDMARK_EXPERIMENTS: tuple[tuple[str, str, str], ...] = (
    ("LIGO GW150914 (2015)", "Direct detection of gravitational waves from two colliding black holes.", "ligo einstein black hole wave"),
    ("EHT M87* & Sgr A* Imaging (2019/2022)", "Radio-interferometry horizon shadow images of supermassive black holes.", "black hole shadow lensing horizon"),
    ("Double-Slit Single-Electron Test", "Single electrons form interference fringes proving wave-particle duality.", "quantum interference feynman wave"),
    ("Michelson-Morley Interferometer (1887)", "Refuted luminiferous aether; proved speed of light c is invariant.", "light speed einstein relativity"),
    ("Eddington Solar Eclipse (1919)", "Confirmed starlight deflection by the Sun matching General Relativity.", "einstein lensing gravity spacetime"),
    ("LHC Higgs Boson Discovery (2012)", "Observed 125 GeV Higgs boson confirming electroweak symmetry breaking.", "cern lhc particle quantum"),
    ("Aspect & Clauser Bell Tests", "Violated Bell inequalities, confirming non-local quantum entanglement.", "entanglement bell quantum schrodinger"),
    ("Hafele-Keating Atomic Clocks (1971)", "Jet-flown atomic clocks directly measured relativistic time dilation.", "time dilation time travel einstein gps"),
    ("Cavendish Torsion Balance (1798)", "Measured Newton's G and Earth's density.", "newton gravity earth mass"),
    ("Rutherford Gold Foil (1909)", "Revealed the dense positively charged atomic nucleus.", "atom nucleus nuclear bohr"),
    ("Stern-Gerlach Beam Split (1922)", "Demonstrated space quantization of intrinsic quantum spin.", "spin quantum dirac magnet"),
    ("Raman Spectroscopy Discovery (1928)", "Observed inelastic photon frequency shift in liquids.", "raman india light photon optics"),
    ("Planck / WMAP / COBE CMB Maps", "Precision-mapped Cosmic Microwave Background confirming Big Bang geometry.", "big bang cmb universe hubble"),
    ("JWST Deep-Field Spectroscopy (2022-2026)", "Observed earliest high-redshift galaxies and exoplanet atmospheres.", "jwst galaxy exoplanet telescope"),
    ("Chandrayaan-3 South Pole Landing (2023)", "First soft landing near lunar south pole; confirmed lunar plasma & sulfur.", "isro moon india space sarabhai"),
    ("SpaceX Starship Tower Catch (2024-2026)", "Mid-air Mechazilla catch of Super Heavy booster advancing orbital reuse.", "elon musk starship mars kardashev"),
    ("Voyager 1 Heliopause Crossing (2012)", "First human craft to enter interstellar space.", "voyager sagan interstellar"),
    ("Gravity Probe B (2004-2011)", "Orbiting gyroscopes measured geodetic precession and frame-dragging.", "einstein frame dragging spacetime"),
    ("NIF Fusion Ignition (2022+)", "Laser inertial confinement achieved target energy gain > 1.", "fusion energy plasma kardashev"),
    ("Vera Rubin Rotation Curves (1970s)", "Flat outer galaxy rotation speeds revealed unseen dark matter halos.", "dark matter rubin galaxy"),
    ("Millikan Oil Drop (1909)", "Measured quantized elementary electric charge e.", "electron charge quantum"),
    ("Davisson-Germer Electron Diffraction (1927)", "Proved de Broglie matter-wave nature of electrons.", "quantum wave electron"),
    ("Pound-Rebka Mossbauer Tower (1959)", "Measured gravitational redshift of gamma rays across 22.5 meters.", "einstein redshift gravity"),
    ("Carl Anderson Positron Cloud Chamber (1932)", "Discovered the positron, verifying Dirac's antimatter prediction.", "antimatter positron dirac"),
    ("Wu Parity Violation (1956)", "Proved weak nuclear interaction violates mirror parity symmetry.", "nuclear particle symmetry"),
    ("Super-Kamiokande Neutrino Oscillation (1998)", "Proved neutrinos have non-zero mass by oscillating flavors.", "neutrino particle solar"),
    ("DART Asteroid Kinetic Impact (2022)", "Altered asteroid Dimorphos's orbit proving planetary defense.", "nasa asteroid orbit newton"),
    ("Galileo Inclined Plane (1604)", "Proved distance scales with time squared under constant gravity.", "galileo gravity motion"),
    ("Faraday Induction Ring (1831)", "Generated electric current from changing magnetic flux.", "faraday induction magnet"),
    ("Hertz Spark-Gap Radio Waves (1887)", "Experimentally generated and detected Maxwell's electromagnetic waves.", "maxwell radio wave light"),
    ("Photoelectric Threshold Measurements (1905/1914)", "Confirmed light ejects electrons in discrete quanta h*f.", "einstein photon quantum"),
    ("Franck-Hertz Mercury Tube (1914)", "Directly confirmed Bohr's discrete atomic excitation energy levels.", "bohr atom quantum"),
    ("Compton X-Ray Scattering (1923)", "Demonstrated photon momentum transfer like relativistic particles.", "photon quantum relativity"),
    ("Foucault Pendulum (1851)", "Visually proved Earth's axial rotation via plane precession.", "earth rotation newton aryabhata"),
    ("Eratosthenes Sun-Shadow Wells (240 BCE)", "Measured Earth's circumference using noon shadow geometry.", "earth geometry astronomy"),
    ("Kepler-Tycho Mars Orbit Reduction (1609)", "Proved planetary orbits are ellipses sweeping equal areas in equal times.", "orbit mars astronomy newton"),
    ("Supernova Type Ia Acceleration (1998)", "Discovered accelerating cosmic expansion driven by dark energy.", "dark energy supernova cosmology"),
    ("Bullet Cluster Lensing Map (2006)", "Separated dark matter gravity center from hot X-ray gas.", "dark matter lensing galaxy"),
    ("CERN ALPHA Antihydrogen Trap (2010+)", "Trapped antimatter atoms and verified gravity pulls antimatter downward.", "antimatter cern dirac gravity"),
    ("Quantum Teleportation Photon Links (1997+)", "Transferred unknown quantum states across fiber and satellite links.", "quantum entanglement teleportation"),
    ("Micius Quantum Satellite (2016)", "Distributed entangled photons across >1,200 km from orbit.", "quantum satellite entanglement"),
    ("Parker Solar Probe Corona Dive (2021+)", "Flew directly through the Sun's Alfven critical magnetic surface.", "sun corona solar nasa"),
    ("New Horizons Pluto Flyby (2015)", "Revealed active nitrogen glaciers and mountain ranges on Pluto.", "pluto kuiper spaceflight"),
    ("Cassini-Huygens Titan Landing (2005)", "Landed on Saturn's moon Titan, revealing liquid methane rivers.", "saturn titan astrobiology"),
    ("Perseverance MOXIE Oxygen Test (2021-2023)", "Converted Martian CO2 atmosphere into breathable oxygen on Mars.", "mars oxygen space colonization"),
    ("Ingenuity Mars Helicopter (2021-2024)", "Executed 72 powered aerodynamic flights in Mars's thin atmosphere.", "mars flight nasa aerodynamics"),
    ("Joule Mechanical Heat Paddle (1843)", "Established conservation of energy between mechanical work and heat.", "energy thermodynamics"),
    ("Kamerlingh Onnes Superconductivity (1911)", "Discovered zero electrical resistance in mercury below 4.2 K.", "superconductor quantum energy"),
    ("Becquerel & Curie Pitchblende Assay (1898)", "Isolated radium and proved nuclear decay releases persistent energy.", "curie nuclear radiation"),
    ("LISA Pathfinder Free-Fall Cube (2015-2017)", "Validated ultra-quiet space gravitational-wave interferometry.", "ligo lisa gravitational waves"),
)

# ── Exact Physics Calculator & 1,000-Scenario Virtual Experiment Lab ─────────

class PhysicsEngine:
    """Computes verified astrophysical numbers directly in Python."""

    @staticmethod
    def schwarzschild_radius_km(solar_masses: float = 10.0) -> float:
        m = max(0.001, float(solar_masses)) * M_SUN
        return (2.0 * G_CONST * m / (C_LIGHT ** 2)) / 1000.0

    @staticmethod
    def hawking_temp_kelvin(solar_masses: float = 10.0) -> float:
        m = max(1e-12, float(solar_masses)) * M_SUN
        return (H_BAR * (C_LIGHT ** 3)) / (8.0 * math.pi * G_CONST * m * K_BOLTZ)

    @staticmethod
    def lorentz_gamma(beta: float = 0.85) -> float:
        b = max(0.0, min(0.999999, float(beta)))
        return 1.0 / math.sqrt(1.0 - b * b)

    @staticmethod
    def grav_time_factor(r_over_rs: float = 1.5) -> float:
        ratio = max(1.0001, float(r_over_rs))
        return math.sqrt(1.0 - 1.0 / ratio)

    @staticmethod
    def escape_velocity_kms(mass_kg: float = M_EARTH, radius_m: float = R_EARTH) -> float:
        return math.sqrt(2.0 * G_CONST * max(1.0, mass_kg) / max(1.0, radius_m)) / 1000.0

    @staticmethod
    def hohmann_transfer_days(r1_au: float = 1.0, r2_au: float = 1.524) -> float:
        a = 0.5 * (max(0.05, r1_au) + max(0.05, r2_au)) * AU_METERS
        half_period_s = math.pi * math.sqrt((a ** 3) / (G_CONST * M_SUN))
        return half_period_s / 86400.0

    @staticmethod
    def kardashev_index(power_watts: float = 2.0e13) -> float:
        return (math.log10(max(1.0, float(power_watts))) - 6.0) / 10.0

    @staticmethod
    def de_broglie_nm(velocity_ms: float = 1.0e6, mass_kg: float = M_ELECTRON) -> float:
        p = max(1e-40, float(mass_kg) * max(1.0, float(velocity_ms)))
        return (H_PLANCK / p) * 1e9

    @classmethod
    def compute_context_metrics(cls, query: str, archetype: str) -> list[str]:
        low = (query or "").lower()
        nums = re.findall(r"\b(\d+(?:\.\d+)?)\b", low)
        first_num = float(nums[0]) if nums else 0.0

        if archetype == "singularity" or "black hole" in low:
            msun = first_num if (1.0 <= first_num <= 1e11) else 4.3e6
            rs_km = cls.schwarzschild_radius_km(msun)
            tf = cls.grav_time_factor(1.25)
            rs_lbl = f"{rs_km / 1e6:.2f}M km" if rs_km >= 1e6 else f"{rs_km:,.1f} km"
            return [f"HORIZON r_s: {rs_lbl}", f"TIME @1.25rs: {tf:.2f}x", "ESCAPE VEL: > c"]

        if archetype == "megastructure" or any(k in low for k in ("kardashev", "dyson", "elon", "starmind", "type")):
            k_now = cls.kardashev_index(2.0e13)
            k_t2 = cls.kardashev_index(3.828e26)
            return [f"EARTH NOW: K={k_now:.2f}", f"STAR TYPE II: K={k_t2:.2f}", "GALAXY III: ~4e37 W"]

        if archetype == "spacetime_fabric" or any(k in low for k in ("einstein", "relativity", "time dilation", "ligo")):
            beta = first_num if (0.01 < first_num < 0.999) else 0.866
            gam = cls.lorentz_gamma(beta)
            return [f"LORENTZ @{beta:.2f}c: {gam:.2f}x", "GPS SHIFT: +38 us/day", "GRAV WAVE: c"]

        if archetype == "orbital_system" or any(k in low for k in ("newton", "mars", "earth", "orbit", "starship")):
            ve_e = cls.escape_velocity_kms(M_EARTH, R_EARTH)
            days = cls.hohmann_transfer_days(1.0, 1.524)
            return [f"EARTH v_esc: {ve_e:.2f} km/s", f"EARTH->MARS: {days:.0f} d", "MARS v_esc: 5.03 km/s"]

        if archetype == "hyper_portal" or any(k in low for k in ("warp", "4d", "5d", "quantum", "wormhole")):
            lam = cls.de_broglie_nm(2.2e6)
            return [f"e- WAVE: {lam:.3f} nm", "4D HYPERCUBE: 16V/32E", "LOCAL LIMIT: c"]

        return ["COSMOS AGE: ~13.8 Gyr", "DARK SECTOR: ~95%", "H_0: ~70 km/s/Mpc"]


class ExperimentLab:
    """Parameterized physics experiment suite: 10 domains x 100 regimes = 1,000 exact runs."""

    DOMAINS: tuple[str, ...] = (
        "black_hole_horizon", "lorentz_time_dilation", "gravity_time_well",
        "planetary_escape", "hohmann_transfer", "kardashev_power",
        "quantum_de_broglie", "hawking_evaporation", "kepler_orbital_period",
        "radioactive_half_life",
    )
    REGIMES_PER_DOMAIN = 100

    @classmethod
    def total_catalog_experiments(cls) -> int:
        return len(LANDMARK_EXPERIMENTS) + (len(cls.DOMAINS) * cls.REGIMES_PER_DOMAIN)

    @classmethod
    def run_experiment(cls, domain: str, regime_idx: int = 50) -> dict[str, Any]:
        idx = max(1, min(cls.REGIMES_PER_DOMAIN, int(regime_idx)))
        dom = domain if domain in cls.DOMAINS else "black_hole_horizon"

        if dom == "black_hole_horizon":
            m_sun = round(1.5 * (1.22 ** (idx - 1)), 2)
            rs = PhysicsEngine.schwarzschild_radius_km(m_sun)
            return {"id": f"EXP-{dom[:4].upper()}-{idx:03d}", "domain": dom,
                    "input": f"M = {m_sun:g} M_sun", "result": f"r_s = {rs:,.2f} km"}

        if dom == "lorentz_time_dilation":
            beta = round(0.01 + (idx - 1) * (0.985 / 99.0), 4)
            g = PhysicsEngine.lorentz_gamma(beta)
            return {"id": f"EXP-LORZ-{idx:03d}", "domain": dom,
                    "input": f"v = {beta:.4f}c", "result": f"gamma = {g:.3f}x clock slowdown"}

        if dom == "gravity_time_well":
            ratio = round(1.05 + (idx - 1) * 0.15, 2)
            f = PhysicsEngine.grav_time_factor(ratio)
            return {"id": f"EXP-WELL-{idx:03d}", "domain": dom,
                    "input": f"r = {ratio:.2f} * r_s", "result": f"local clock = {f:.4f}x distant clock"}

        if dom == "planetary_escape":
            mass_m = round(0.1 + idx * 0.25, 2)
            rad_m = round(0.5 + (idx % 20) * 0.15, 2)
            ve = PhysicsEngine.escape_velocity_kms(M_EARTH * mass_m, R_EARTH * rad_m)
            return {"id": f"EXP-ESCP-{idx:03d}", "domain": dom,
                    "input": f"{mass_m} M_earth, {rad_m} R_earth", "result": f"v_esc = {ve:.2f} km/s"}

        if dom == "hohmann_transfer":
            r2 = round(1.1 + idx * 0.12, 2)
            days = PhysicsEngine.hohmann_transfer_days(1.0, r2)
            return {"id": f"EXP-HOHM-{idx:03d}", "domain": dom,
                    "input": f"1.0 AU -> {r2:.2f} AU", "result": f"transit = {days:.1f} days"}

        if dom == "kardashev_power":
            exp_p = 12.0 + (idx - 1) * (26.0 / 99.0)
            k = PhysicsEngine.kardashev_index(10.0 ** exp_p)
            return {"id": f"EXP-KARD-{idx:03d}", "domain": dom,
                    "input": f"P = 10^{exp_p:.2f} W", "result": f"Kardashev K = {k:.2f}"}

        if dom == "quantum_de_broglie":
            vel = 1.0e5 * idx
            lam = PhysicsEngine.de_broglie_nm(vel)
            return {"id": f"EXP-QDBR-{idx:03d}", "domain": dom,
                    "input": f"e- v = {vel:.2e} m/s", "result": f"lambda = {lam:.4f} nm"}

        if dom == "hawking_evaporation":
            m_sun = round(0.5 * idx, 1)
            tk = PhysicsEngine.hawking_temp_kelvin(m_sun)
            return {"id": f"EXP-HAWK-{idx:03d}", "domain": dom,
                    "input": f"M = {m_sun} M_sun", "result": f"T_H = {tk:.3e} K"}

        if dom == "kepler_orbital_period":
            au = round(0.2 + idx * 0.15, 2)
            yrs = math.sqrt(au ** 3)
            return {"id": f"EXP-KEPL-{idx:03d}", "domain": dom,
                    "input": f"a = {au:.2f} AU", "result": f"period = {yrs:.2f} Earth yrs"}

        # radioactive_half_life
        hl = float(idx)
        rem = 100.0 * (0.5 ** (3.0 / max(0.5, hl)))
        return {"id": f"EXP-DCAY-{idx:03d}", "domain": dom,
                "input": f"t_1/2 = {hl:.0f} yr @ t=3yr", "result": f"remaining = {rem:.2f}%"}

    @classmethod
    def pick_for_query(cls, query: str, archetype: str) -> dict[str, Any]:
        low = (query or "").lower()
        seed = (sum(ord(ch) for ch in low) % 85) + 10
        if "hawking" in low:
            return cls.run_experiment("hawking_evaporation", seed)
        if archetype == "singularity" or "black hole" in low:
            return cls.run_experiment("black_hole_horizon", seed)
        if "kardashev" in low or "dyson" in low or "elon" in low:
            return cls.run_experiment("kardashev_power", seed)
        if "mars" in low or "starship" in low:
            return cls.run_experiment("hohmann_transfer", 4)
        if archetype == "orbital_system" or "newton" in low:
            return cls.run_experiment("planetary_escape", seed)
        if archetype == "spacetime_fabric" or "einstein" in low:
            return cls.run_experiment("lorentz_time_dilation", seed)
        if archetype == "hyper_portal" or "quantum" in low:
            return cls.run_experiment("quantum_de_broglie", seed)
        if "decay" in low or "curie" in low or "nuclear" in low:
            return cls.run_experiment("radioactive_half_life", seed)
        return cls.run_experiment("kepler_orbital_period", seed)


# ── Local Weighted Knowledge Retrieval ───────────────────────────────────────

def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) >= 2}


def search_vault(query: str, top_k: int = 3) -> dict[str, Any]:
    """Rank 25 scientists, 100 books, 50 historic experiments, and run 1 virtual lab test."""
    q_toks = _tokens(query)
    low = (query or "").lower()

    scored_sci: list[tuple[float, dict[str, Any]]] = []
    for sci in SCIENTISTS:
        score = 10.0 if (sci["name"].lower() in low or sci["id"] in low) else 0.0
        hay = f"{sci['name']} {sci['domain']} {sci['breakthrough']} {' '.join(sci['tags'])}".lower()
        score += len(q_toks & _tokens(hay)) * 1.7
        for tag in sci["tags"]:
            if tag in low:
                score += 3.0
        if score > 0.0:
            scored_sci.append((score, sci))
    scored_sci.sort(key=lambda x: -x[0])
    top_sci = [s for _, s in scored_sci[:top_k]]

    scored_books: list[tuple[float, dict[str, str]]] = []
    for title, author, topics in LANDMARK_BOOKS:
        hay = f"{title} {author} {topics}".lower()
        sc = len(q_toks & _tokens(hay)) * 1.6 + (4.5 if author.lower() in low else 0.0)
        if sc > 0.0:
            scored_books.append((sc, {"title": title, "author": author, "topic": topics}))
    scored_books.sort(key=lambda x: -x[0])
    top_books = [b for _, b in scored_books[:4]]

    scored_exp: list[tuple[float, dict[str, str]]] = []
    for name, res, tags in LANDMARK_EXPERIMENTS:
        hay = f"{name} {res} {tags}".lower()
        sc = len(q_toks & _tokens(hay)) * 1.6
        if sc > 0.0:
            scored_exp.append((sc, {"name": name, "result": res}))
    scored_exp.sort(key=lambda x: -x[0])
    top_exp = [e for _, e in scored_exp[:3]]

    primary_arch = top_sci[0]["archetype"] if top_sci else "cosmic_nebula"
    lab_run = ExperimentLab.pick_for_query(query, primary_arch)

    return {
        "scientists": top_sci,
        "books": top_books,
        "experiments": top_exp,
        "lab_run": lab_run,
        "suggested_archetype": primary_arch,
        "vault_stats": {
            "scientists": len(SCIENTISTS),
            "books": len(LANDMARK_BOOKS),
            "historic_experiments": len(LANDMARK_EXPERIMENTS),
            "computable_lab_experiments": ExperimentLab.total_catalog_experiments(),
        },
    }