# Package Tracker (Home Assistant)

Track parcels from DHL and UPS (official APIs), PostNL (unofficial public endpoint) and GLS/DPD (stubs, to be implemented).

## Install via HACS
HACS → ⋮ → Custom repositories → add this repo as **Integration**, install, restart,
then Settings → Devices & services → Add integration → Package Tracker.

## Add a parcel
Developer tools → Actions → `package_tracker.add_package`
(carrier, tracking_number, optional postal_code and name).
**PostNL requires the recipient's postal code** (no credentials needed). PostNL uses an unofficial endpoint, so it may break without notice.

## Notifications
The integration fires `package_tracker_status_changed`:

```yaml
alias: Package status push
triggers:
  - trigger: event
    event_type: package_tracker_status_changed
actions:
  - action: notify.mobile_app_samsung_a56
    data:
      title: "📦 {{ trigger.event.data.name }}"
      message: >
        {{ trigger.event.data.new_status | replace('_', ' ') | capitalize }}
        {% if trigger.event.data.location %}({{ trigger.event.data.location }}){% endif %}
```
