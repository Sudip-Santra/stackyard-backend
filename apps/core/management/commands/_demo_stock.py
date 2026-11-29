"""
Synthetic demo stock for `seed_demo`. Times are relative to "now" so the demo
always looks recent; the content (pallets, locations, order) is fixed, so a
fresh database always gets the same picture.

Each entry: (pallet_number, barcode, product, quantity, location, loaded_hours_ago,
             loader, unloaded_hours_ago or None)
`loader` is a demo role ("technician" / "admin").
"""

IN_STOCK = [
    ("PLT-1001", "8901234500011", "Copper wire spools 2.5mm", 48, "B1", 140, "technician"),
    ("PLT-1004", "8901234500042", "Hydraulic fittings kit", 120, "D1", 96, "technician"),
    ("PLT-1007", "8901234500073", "Corrugated boxes 40x30", 600, "A2", 90, "technician"),
    ("PLT-1009", "8901234500097", "Bearing assembly 6204", 250, "C2", 72, "technician"),
    ("PLT-1012", "8901234500127", "LED panel 60x60", 36, "E2", 60, "technician"),
    ("PLT-1015", "8901234500158", "Industrial adhesive 5L", 64, "B3", 50, "technician"),
    ("PLT-1018", "8901234500189", "Steel brackets M8", 900, "D3", 30, "admin"),
    ("PLT-1021", "8901234500219", "PVC conduit 25mm", 180, "A4", 26, "technician"),
    ("PLT-1023", "8901234500233", "Safety helmets", 75, "C4", 9, "technician"),
    ("PLT-1026", "8901234500264", "Thermal paper rolls", 320, "E4", 5, "technician"),
    ("PLT-1028", "8901234500288", "Lubricant drums 20L", 16, "B5", 3, "technician"),
]

# Pallets that came in and have already left (gives the movement log unloads).
DEPARTED = [
    ("PLT-0952", "8901234509521", "Cardboard tubes 1m", 300, "B2", 260, "technician", 150),
    ("PLT-0958", "8901234509583", "Aluminium sheets 2mm", 80, "C1", 240, "technician", 130),
    ("PLT-0961", "8901234509613", "Rubber gaskets kit", 500, "E1", 230, "admin", 118),
    ("PLT-0965", "8901234509651", "Office chairs (flat-pack)", 24, "D2", 220, "technician", 100),
    ("PLT-0970", "8901234509705", "Printer toner cartridges", 90, "A3", 210, "technician", 80),
    ("PLT-0974", "8901234509743", "Water bottles 1L", 720, "C3", 200, "technician", 60),
    ("PLT-0979", "8901234509798", "Extension cords 5m", 150, "E5", 190, "technician", 48),
    ("PLT-0983", "8901234509835", "Shrink wrap rolls", 60, "D4", 180, "technician", 28),
    ("PLT-1016", "8901234500165", "Glass jars 500ml", 400, "E3", 120, "technician", 44),
    ("PLT-1019", "8901234500196", "Cable ties 300mm", 1000, "C5", 70, "technician", 22),
    ("PLT-1024", "8901234500240", "Packing foam sheets", 220, "D5", 30, "technician", 4),
]
