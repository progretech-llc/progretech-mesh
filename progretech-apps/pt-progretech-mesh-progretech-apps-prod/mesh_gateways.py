"""Independently connected owner gateways back one account fleet."""


def activate(registry, sockets, gateway_id):
    host = registry[gateway_id]
    if not host.get('owner_id') or host.get('control_center_gateway'):
        raise ValueError('owned_gateway_required')
    # Enrolling a second machine must not disconnect the owner's first machine.
    host.update(gateway_active=True, gateway_superseded=False, gateway_activation_pending=False)


def visible(row, registry):
    host = registry.get(row.get('control_center_gateway'), row)
    return not host.get('gateway_superseded')
