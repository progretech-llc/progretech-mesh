"""Account-owned removal independent of the remote runtime's health."""
from flask import current_app
import threading

REMOVED_AGENT_IDS = set()


def remove_owned_agent(agent_id, owner, registry, gateways):
    record = registry.get(agent_id)
    if not record or record.get('owner_id') != owner:
        return None
    removed = {aid for aid, row in list(registry.items())
               if row.get('owner_id') == owner and (aid == agent_id or row.get('control_center_gateway') == agent_id)}
    store = current_app.extensions.get('mesh_account_store')
    if store is not None:
        store.mark_removed(removed)
    REMOVED_AGENT_IDS.update(removed)
    parent = registry.get(record.get('control_center_gateway'), {})
    if parent.get('owner_id') == owner:
        parent['removed_agents'] = sorted(set(parent.get('removed_agents', [])) | removed)
        parent['identified_agents'] = [item for item in parent.get('identified_agents', []) if item.get('id') not in removed]
    for aid in removed:
        registry.pop(aid, None)
        socket = gateways.pop(aid, None)
        if socket:
            # Broken transports cannot delay an account-owned membership change.
            def close_transport(target=socket):
                try:
                    target.close()
                except Exception:
                    pass
            threading.Thread(target=close_transport, daemon=True, name='mesh-removed-transport').start()
    if store is not None:
        store.save(registry)
    return {'id': agent_id, 'name': record.get('name', agent_id), 'ids': sorted(removed)}
