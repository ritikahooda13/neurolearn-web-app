"""Subjects, concept graph (prerequisites) and the offline question bank."""

SUBJECTS = {
    "cs": {"title": "Computer Science & AI", "concepts": [
        ("Variables & Data Types", []),
        ("Control Flow", ["Variables & Data Types"]),
        ("Functions", ["Control Flow"]),
        ("Object Oriented Programming", ["Functions"]),
        ("Data Structures - Arrays", ["Variables & Data Types"]),
        ("Data Structures - Linked Lists", ["Data Structures - Arrays"]),
        ("Sorting Algorithms", ["Data Structures - Arrays"]),
        ("Searching Algorithms", ["Data Structures - Arrays"]),
        ("Recursion", ["Functions"]),
        ("Dynamic Programming", ["Recursion"]),
        ("Neural Networks Basics", ["Functions"]),
        ("Backpropagation", ["Neural Networks Basics"]),
        ("CNNs", ["Backpropagation"]),
        ("Attention Mechanism", ["Neural Networks Basics"]),
        ("Transformers", ["Attention Mechanism"]),
    ]},
    "ee": {"title": "Electrical Engineering", "concepts": [
        ("Voltage, Current & Resistance", []),
        ("Ohm's Law & Power", ["Voltage, Current & Resistance"]),
        ("Series & Parallel Circuits", ["Ohm's Law & Power"]),
        ("Kirchhoff's Laws", ["Series & Parallel Circuits"]),
        ("Capacitors & Inductors", ["Voltage, Current & Resistance"]),
        ("AC Circuits & Power Factor", ["Capacitors & Inductors"]),
        ("Transformers", ["AC Circuits & Power Factor"]),
        ("Diodes & Transistors", ["Ohm's Law & Power"]),
        ("Electric Machines", ["Transformers"]),
        ("Digital Logic", []),
    ]},
    "me": {"title": "Mechanical Engineering", "concepts": [
        ("Forces & Free-Body Diagrams", []),
        ("Stress & Strain", ["Forces & Free-Body Diagrams"]),
        ("Beams & Bending", ["Stress & Strain"]),
        ("Laws of Thermodynamics", []),
        ("Heat Transfer", ["Laws of Thermodynamics"]),
        ("Fluid Mechanics", []),
        ("Engines & Cycles", ["Laws of Thermodynamics"]),
        ("Kinematics of Machines", ["Forces & Free-Body Diagrams"]),
        ("Materials & Failure", ["Stress & Strain"]),
    ]},
    "law": {"title": "Law (General Principles)", "concepts": [
        ("Sources of Law", []),
        ("Contract Basics", ["Sources of Law"]),
        ("Tort Law (Negligence)", ["Sources of Law"]),
        ("Criminal Law Principles", ["Sources of Law"]),
        ("Constitutional Law Basics", ["Sources of Law"]),
        ("Intellectual Property", ["Contract Basics"]),
        ("Property Law", ["Contract Basics"]),
        ("Legal Procedure & Evidence", ["Criminal Law Principles"]),
    ]},
    "sci": {"title": "Science (Physics, Chemistry, Biology)", "concepts": [
        ("Newton's Laws", []),
        ("Energy & Work", ["Newton's Laws"]),
        ("Waves & Optics", []),
        ("Electricity & Magnetism", []),
        ("Atoms & the Periodic Table", []),
        ("Chemical Bonding", ["Atoms & the Periodic Table"]),
        ("Acids, Bases & pH", ["Chemical Bonding"]),
        ("Cell Biology", []),
        ("Genetics & DNA", ["Cell Biology"]),
        ("Evolution & Ecology", ["Genetics & DNA"]),
    ]},
    "math": {"title": "Math for Machine Learning", "concepts": [
        ("Linear Algebra Basics", []),
        ("Probability Basics", []),
        ("Statistics Basics", ["Probability Basics"]),
        ("Calculus for ML", []),
        ("Optimization & Gradient Descent", ["Calculus for ML"]),
    ]},
}


def concepts_of(subject):
    return [{"name": n, "prereqs": p} for n, p in SUBJECTS[subject]["concepts"]]


# concept -> [(question, options, correct_index, explanation, difficulty 0..1)]
BANK = {
    "Variables & Data Types": [("In Python, which of these data types is immutable?", ["list", "dict", "tuple", "set"], 2, "Tuples cannot be changed after creation; lists, dicts and sets can.", 0.2)],
    "Control Flow": [("Which statement skips the rest of the current loop iteration and moves to the next one?", ["break", "continue", "pass", "return"], 1, "`continue` jumps to the next iteration; `break` exits the loop entirely.", 0.2)],
    "Functions": [("In Python, what does a function without a return statement return?", ["0", "None", "An empty string", "It raises an error"], 1, "Such a function implicitly returns None.", 0.2)],
    "Object Oriented Programming": [("Which OOP principle hides internal state and exposes it only through methods?", ["Inheritance", "Polymorphism", "Encapsulation", "Abstraction of loops"], 2, "Encapsulation bundles data with methods and restricts direct access.", 0.3)],
    "Data Structures - Arrays": [("What is the time complexity of accessing arr[i] by index?", ["O(n)", "O(log n)", "O(1)", "O(n log n)"], 2, "Arrays give constant-time random access via address arithmetic.", 0.2)],
    "Data Structures - Linked Lists": [("Inserting a node at the head of a singly linked list takes:", ["O(1)", "O(n)", "O(log n)", "O(n^2)"], 0, "You only re-point the head; no traversal is needed.", 0.3)],
    "Sorting Algorithms": [
        ("What is the average-case time complexity of merge sort?", ["O(n)", "O(n^2)", "O(n log n)", "O(log n)"], 2, "Merge sort splits log n times and merges n elements per level.", 0.3),
        ("Which sort is stable AND guarantees O(n log n) in the worst case?", ["Quick sort", "Heap sort", "Merge sort", "Selection sort"], 2, "Merge sort is stable with guaranteed O(n log n); quick sort can hit O(n^2) and heap sort is not stable.", 0.6)],
    "Searching Algorithms": [
        ("Binary search requires the data to be:", ["Sorted", "Stored in a hash table", "In a linked list", "All unique"], 0, "Binary search halves the range, which only works on sorted data.", 0.2),
        ("What is the time complexity of binary search?", ["O(n)", "O(log n)", "O(n log n)", "O(1)"], 1, "The search space halves each step.", 0.3)],
    "Recursion": [
        ("What must a recursive function have to avoid infinite recursion?", ["A loop", "A base case", "A global variable", "Multiple return types"], 1, "The base case stops the recursion.", 0.2),
        ("What is the time complexity of naive recursive Fibonacci fib(n)=fib(n-1)+fib(n-2)?", ["O(n)", "O(n log n)", "O(2^n) (exponential)", "O(log n)"], 2, "Each call branches into two overlapping calls, giving exponential growth.", 0.6)],
    "Dynamic Programming": [("Which two properties make a problem suitable for dynamic programming?", ["Overlapping subproblems and optimal substructure", "Sorted input and unique keys", "A graph with cycles", "Randomness and greedy choice"], 0, "DP reuses answers to overlapping subproblems and builds optimal solutions from optimal sub-solutions.", 0.4)],
    "Neural Networks Basics": [
        ("What is the role of a non-linear activation function?", ["Lets the network model non-linear relationships", "Reduces dataset size", "Initialises the weights", "Computes the loss"], 0, "Without non-linearity, stacked layers collapse into one linear map.", 0.3),
        ("A network made only of linear layers with no activations is equivalent to:", ["A deep non-linear model", "A single linear transformation", "A CNN", "A decision tree"], 1, "Composition of linear maps is linear.", 0.5)],
    "Backpropagation": [
        ("Backpropagation computes gradients using which rule?", ["Bayes' rule", "Chain rule", "L'Hopital's rule", "Trapezoidal rule"], 1, "Gradients flow backwards layer by layer via the chain rule.", 0.3),
        ("If the learning rate in gradient descent is far too large, the loss typically:", ["Diverges or oscillates", "Always converges faster", "Becomes exactly zero", "Is unaffected"], 0, "Huge steps overshoot the minimum.", 0.4)],
    "CNNs": [
        ("What do convolution filters mainly learn to detect?", ["Local patterns such as edges and textures", "Class labels directly", "The image file format", "Random noise"], 0, "Filters slide over the input and respond to local patterns.", 0.3),
        ("What does max pooling do?", ["Downsamples feature maps by keeping the strongest activation per region", "Adds more channels", "Applies softmax", "Normalises labels"], 0, "It reduces spatial size and adds small translation invariance.", 0.4)],
    "Transformers": [
        ("Which mechanism lets a Transformer weigh how relevant each token is to every other token?", ["Pooling", "Self-attention", "Dropout", "Batch normalisation"], 1, "Self-attention computes pairwise relevance between tokens.", 0.3),
        ("Why do Transformers add positional encodings?", ["To reduce overfitting", "Self-attention alone has no notion of token order", "To speed up softmax", "To normalise embeddings"], 1, "Attention is permutation-invariant, so order must be injected.", 0.5)],
    "Attention Mechanism": [
        ("In attention, the output for each query is:", ["A weighted sum of the Value vectors", "The largest Key vector", "The mean of all Queries", "The softmax of V"], 0, "Weights come from softmax(QK^T / sqrt(d_k)) and are applied to V.", 0.4),
        ("Why is the dot product divided by sqrt(d_k) in scaled dot-product attention?", ["To keep scores from growing large and saturating the softmax", "To make it run faster", "To make keys orthogonal", "To apply dropout"], 0, "Large dot products push softmax into regions with tiny gradients.", 0.6)],
    "Linear Algebra Basics": [("Multiplying a 2x3 matrix by a 3x4 matrix gives:", ["A 2x4 matrix", "A 3x3 matrix", "A 4x2 matrix", "It is undefined"], 0, "Inner dimensions (3 and 3) match; the result has the outer dimensions 2x4.", 0.3)],
    "Probability Basics": [("If events A and B are independent, P(A and B) equals:", ["P(A) + P(B)", "P(A) * P(B)", "P(A) / P(B)", "P(A) - P(B)"], 1, "Independence means the joint probability is the product.", 0.3)],
    "Statistics Basics": [("Which measure of centre is most robust to outliers?", ["Mean", "Median", "Range", "Variance"], 1, "The median depends only on the middle value, not on extreme values.", 0.3)],
    "Calculus for ML": [
        ("The derivative of x^2 with respect to x is:", ["x", "2x", "x^2", "2"], 1, "Power rule: d/dx x^n = n x^(n-1).", 0.2),
        ("The gradient of f(x, y) = x^2 + y^2 at the point (1, 2) is:", ["(2, 4)", "(1, 2)", "(2, 2)", "(4, 2)"], 0, "The gradient is (2x, 2y) = (2, 4).", 0.6)],
    "Optimization & Gradient Descent": [("Gradient descent updates parameters in which direction?", ["Along the gradient", "Opposite to the gradient", "Perpendicular to the gradient", "Randomly"], 1, "It steps against the gradient to reduce the loss.", 0.3)],

    # ---------------- Electrical Engineering
    "Voltage, Current & Resistance": [("Which unit is used to measure electric current?", ["Volt", "Ampere", "Ohm", "Watt"], 1, "Current is measured in amperes (A); volts measure potential difference, ohms resistance and watts power.", 0.2)],
    "Ohm's Law & Power": [
        ("A 12 V supply is connected across a 4 ohm resistor. What current flows?", ["0.33 A", "3 A", "48 A", "8 A"], 1, "I = V/R = 12/4 = 3 A.", 0.3),
        ("A 230 V appliance carries 5 A. What power does it draw?", ["46 W", "1150 W", "235 W", "57.5 W"], 1, "P = V x I = 230 x 5 = 1150 W.", 0.4)],
    "Series & Parallel Circuits": [("Two 10 ohm resistors are connected in parallel. What is the equivalent resistance?", ["20 ohm", "10 ohm", "5 ohm", "2.5 ohm"], 2, "For two equal resistors in parallel, R_eq = R/2 = 5 ohm.", 0.3)],
    "Kirchhoff's Laws": [
        ("Kirchhoff's Current Law states that at any node:", ["The sum of currents entering equals the sum leaving", "The sum of voltages is zero", "Power in equals power out", "Resistance is constant"], 0, "KCL is conservation of charge: the currents into a node equal the currents out.", 0.3),
        ("Kirchhoff's Voltage Law says that around any closed loop:", ["The algebraic sum of voltage rises and drops is zero", "The total current is zero", "The resistances sum to zero", "Power is constant"], 0, "KVL: the algebraic sum of voltages around a closed loop is zero.", 0.35)],
    "Capacitors & Inductors": [("A capacitor stores energy in:", ["A magnetic field", "An electric field", "Heat", "A chemical reaction"], 1, "A capacitor stores energy in the electric field between its plates; an inductor uses a magnetic field.", 0.3)],
    "AC Circuits & Power Factor": [
        ("In an AC circuit, the power factor is the cosine of:", ["The phase angle between voltage and current", "The frequency", "The peak voltage", "The resistance"], 0, "PF = cos(phi), where phi is the phase angle between voltage and current.", 0.5),
        ("The RMS value of a sinusoidal voltage with a 325 V peak is about:", ["230 V", "325 V", "460 V", "163 V"], 0, "V_rms = V_peak / sqrt(2) = 325 / 1.414 = about 230 V.", 0.5)],
    "Transformers": [("An ideal transformer has 100 primary turns and 500 secondary turns. With 20 V on the primary, the secondary voltage is:", ["4 V", "100 V", "20 V", "500 V"], 1, "Vs/Vp = Ns/Np, so Vs = 20 x 500/100 = 100 V.", 0.4)],
    "Diodes & Transistors": [("An ideal diode mainly allows current to flow:", ["In both directions", "In one direction only", "Only at high frequency", "Only when heated"], 1, "A diode conducts when forward-biased and blocks current when reverse-biased.", 0.25)],
    "Electric Machines": [("In a DC motor, torque is produced by the interaction of:", ["Armature current and the magnetic field", "Voltage and resistance only", "Capacitance and inductance", "Friction and load"], 0, "The force on a current-carrying conductor in a magnetic field (F = BIL) produces torque.", 0.4)],
    "Digital Logic": [("The output of a 2-input NAND gate is LOW only when:", ["Both inputs are HIGH", "Both inputs are LOW", "The inputs differ", "Either input is HIGH"], 0, "NAND = NOT(AND), so the output is 0 only when both inputs are 1.", 0.3)],
    # ---------------- Mechanical Engineering
    "Forces & Free-Body Diagrams": [("For a body in static equilibrium, the net force and net moment are:", ["Both zero", "Net force zero, moment non-zero", "Both equal to the weight", "Both at maximum"], 0, "Static equilibrium requires the sum of forces = 0 and the sum of moments = 0.", 0.25)],
    "Stress & Strain": [
        ("Stress is defined as:", ["Force per unit area", "Change in length per unit length", "Force times distance", "Mass per unit volume"], 0, "Stress = F/A. Strain is the relative deformation, delta L / L.", 0.2),
        ("A 10 kN axial load acts on a rod of cross-section 100 mm2. The stress is:", ["100 MPa", "1 MPa", "10 MPa", "1000 MPa"], 0, "Stress = 10 000 N / 100 mm2 = 100 N/mm2 = 100 MPa.", 0.4)],
    "Beams & Bending": [("For a simply supported beam with a central point load, the maximum bending moment occurs:", ["At the supports", "At midspan under the load", "At one quarter of the span", "It is the same everywhere"], 1, "M_max = PL/4 at the load point (midspan).", 0.4)],
    "Laws of Thermodynamics": [
        ("The first law of thermodynamics is a statement of:", ["Conservation of energy", "Increase of entropy", "Absolute zero being unreachable", "Conservation of momentum"], 0, "delta U = Q - W: energy is conserved.", 0.25),
        ("According to the second law, the entropy of an isolated system:", ["Never decreases", "Always decreases", "Stays zero", "Equals the temperature"], 0, "For an isolated system, entropy never decreases (it increases or stays the same).", 0.4)],
    "Heat Transfer": [("Which mode of heat transfer needs no medium?", ["Radiation", "Conduction", "Convection", "Diffusion"], 0, "Thermal radiation can travel through a vacuum, e.g. sunlight.", 0.25)],
    "Fluid Mechanics": [("Bernoulli's equation for ideal flow relates:", ["Pressure, velocity and elevation", "Stress and strain", "Torque and speed", "Voltage and current"], 0, "p + 0.5 rho v^2 + rho g h is constant along a streamline.", 0.35)],
    "Engines & Cycles": [("The ideal Carnot efficiency between reservoirs at 600 K and 300 K is:", ["50%", "100%", "25%", "75%"], 0, "Efficiency = 1 - Tc/Th = 1 - 300/600 = 0.5.", 0.45)],
    "Kinematics of Machines": [("A planar four-bar linkage with one fixed link has how many degrees of freedom?", ["1", "2", "3", "0"], 0, "Grubler: F = 3(n - 1) - 2j = 3(3) - 2(4) = 1.", 0.55)],
    "Materials & Failure": [("Fatigue failure is caused by:", ["Repeated cyclic loading", "A single overload", "High temperature only", "Corrosion only"], 0, "Fatigue occurs under repeated cyclic stresses, often well below the yield strength.", 0.35)],
    # ---------------- Law (general principles; details differ by country)
    "Sources of Law": [("Which of these is a primary source of law?", ["A statute passed by the legislature", "A law-review article", "A newspaper editorial", "A textbook"], 0, "Primary sources are the law itself: constitutions, statutes, regulations and court decisions. Articles and textbooks are secondary.", 0.25)],
    "Contract Basics": [
        ("Which elements are generally required to form a valid contract?", ["Offer, acceptance and consideration (or its equivalent)", "A written document in every case", "Payment in cash", "A notary stamp"], 0, "Most legal systems require offer, acceptance, intention to create legal relations and consideration (or a lawful object/cause).", 0.35),
        ("A contract made under duress (coercion) is generally:", ["Voidable by the coerced party", "Always fully enforceable", "Automatically void for both parties", "Enforceable only if written"], 0, "Duress usually makes a contract voidable at the option of the victim.", 0.45)],
    "Tort Law (Negligence)": [("In negligence, the claimant generally must prove:", ["Duty of care, breach, causation and damage", "Intent to harm", "A criminal conviction", "A written contract"], 0, "Negligence requires a duty of care, breach of it, causation and resulting loss.", 0.35)],
    "Criminal Law Principles": [
        ("'Actus reus' refers to:", ["The guilty act (physical element)", "The guilty mind", "The standard of proof", "The sentence"], 0, "Actus reus is the prohibited act; mens rea is the guilty mind.", 0.3),
        ("In most criminal trials the prosecution must prove guilt:", ["Beyond reasonable doubt", "On the balance of probabilities", "By mere suspicion", "By the defendant's silence"], 0, "Criminal cases require proof beyond reasonable doubt; civil cases use a lower standard.", 0.3)],
    "Constitutional Law Basics": [("The doctrine of separation of powers divides government into:", ["Legislature, executive and judiciary", "Federal and local only", "Parties and voters", "Courts and police"], 0, "It allocates law-making, enforcement and adjudication to different branches.", 0.25)],
    "Intellectual Property": [("Copyright protects:", ["The original expression of ideas, not the ideas themselves", "Any idea, even if unwritten", "Only inventions", "Only brand names"], 0, "Copyright covers original works of authorship; ideas and facts are not protected. Patents protect inventions and trademarks protect brands.", 0.35)],
    "Property Law": [("Ownership of property is best described as:", ["The legal right to possess, use and dispose of a thing", "Physical possession only", "A temporary permission", "A tax obligation"], 0, "Ownership is the bundle of rights to possess, use and dispose of property, subject to the law.", 0.3)],
    "Legal Procedure & Evidence": [("Hearsay evidence is generally:", ["An out-of-court statement offered for its truth, often inadmissible", "Direct eyewitness testimony", "A physical exhibit", "Expert opinion"], 0, "Hearsay is usually excluded unless an exception applies (rules vary by jurisdiction).", 0.5)],
    # ---------------- Science
    "Newton's Laws": [("Newton's second law is expressed as:", ["F = ma", "E = mc^2", "V = IR", "PV = nRT"], 0, "The net force equals mass times acceleration.", 0.2)],
    "Energy & Work": [("A 2 kg object moves at 3 m/s. Its kinetic energy is:", ["9 J", "6 J", "18 J", "3 J"], 0, "KE = 0.5 x m x v^2 = 0.5 x 2 x 9 = 9 J.", 0.35)],
    "Waves & Optics": [("Which wave property determines the colour of visible light?", ["Wavelength (frequency)", "Amplitude", "Speed in vacuum", "Polarisation"], 0, "Colour corresponds to wavelength/frequency; amplitude relates to brightness.", 0.3)],
    "Electricity & Magnetism": [("Moving electric charges produce:", ["A magnetic field", "Only gravity", "The nuclear force", "No field"], 0, "Electric currents create magnetic fields (Oersted/Ampere).", 0.3)],
    "Atoms & the Periodic Table": [("The atomic number of an element equals the number of:", ["Protons in its nucleus", "Neutrons", "Electrons plus neutrons", "Isotopes"], 0, "Atomic number Z is the number of protons.", 0.25)],
    "Chemical Bonding": [("In a covalent bond, atoms:", ["Share electron pairs", "Transfer electrons completely", "Share protons", "Lose neutrons"], 0, "Covalent bonds involve shared electrons; ionic bonds involve electron transfer.", 0.3)],
    "Acids, Bases & pH": [("A solution with pH 3 is:", ["Acidic", "Neutral", "Basic", "Metallic"], 0, "pH below 7 is acidic, 7 is neutral and above 7 is basic.", 0.2)],
    "Cell Biology": [("Which organelle is the main site of ATP production in eukaryotic cells?", ["Mitochondrion", "Ribosome", "Golgi apparatus", "Lysosome"], 0, "Mitochondria carry out oxidative phosphorylation to make most of the cell's ATP.", 0.25)],
    "Genetics & DNA": [("Which base pairs with adenine in DNA?", ["Thymine", "Cytosine", "Guanine", "Uracil"], 0, "A pairs with T in DNA (in RNA, A pairs with U).", 0.3)],
    "Evolution & Ecology": [("Natural selection acts primarily on:", ["Heritable variation among individuals", "Acquired habits only", "Random mutation alone", "Geographic names"], 0, "Individuals with heritable traits that improve survival and reproduction leave more offspring.", 0.35)],
}
