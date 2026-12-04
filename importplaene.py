"""Importpläne: Zeilennummern beginnen bei 1."""
TANK = {
    'delimiter': ';', 'decimal': ',', 'encoding': 'utf-8',
    'title_row': 1, 'metadata_start': 2, 'metadata_end': 6,
    'metadata_del': ';', 'column_names': 8, 'units': 9, 'measurement': 10,
    'kanaele': {'t_temperatur': ['Tank A', 'Tank B', 'Kryo-Referenz'], 't_druck': ['Tankdruck']},
    'plot_gruppen': {
        'Tanktemperaturen': {'zeitspalte': 't_temperatur', 'kanaele': ['Tank A', 'Tank B']},
        'Kryo-Referenz': {'zeitspalte': 't_temperatur', 'kanaele': ['Kryo-Referenz']},
        'Tankdruck': {'zeitspalte': 't_druck', 'kanaele': ['Tankdruck']},
    },
}
PUMPE = {
    'delimiter': '\t', 'decimal': '.', 'encoding': 'utf-8',
    'title_row': 1, 'metadata_start': 2, 'metadata_end': 4,
    'metadata_del': '\t', 'column_names': 6, 'units': 6, 'measurement': 7,
    'kanaele': {'t_flow': ['Volumenstrom'], 'Zeit Druck': ['Druck Einlass', 'Druck Auslass', 'Öltemperatur']},
    'plot_gruppen': {
        'Volumenstrom': {'zeitspalte': 't_flow', 'kanaele': ['Volumenstrom']},
        'Druck Einlass': {'zeitspalte': 'Zeit Druck', 'kanaele': ['Druck Einlass']},
        'Druck Auslass': {'zeitspalte': 'Zeit Druck', 'kanaele': ['Druck Auslass']},
        'Öltemperatur': {'zeitspalte': 'Zeit Druck', 'kanaele': ['Öltemperatur']},
    },
}
