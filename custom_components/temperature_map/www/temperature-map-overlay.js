/**
 * Temperature Map Overlay Card
 *
 * A custom Lovelace card that displays a temperature map image entity
 * with clickable sensor dots overlaid on top.
 *
 * Configuration (minimal - reads from entity attributes):
 * type: custom:temperature-map-overlay
 * image_entity: image.temperature_map_living_room
 *
 * Or with explicit configuration (overrides entity attributes):
 * type: custom:temperature-map-overlay
 * image_entity: image.temperature_map_living_room
 * sensors:
 *   - entity: sensor.living_room_temp
 *     x: 100
 *     y: 100
 *   - entity: sensor.bedroom_temp
 *     x: 200
 *     y: 150
 * rotation: 0  # Optional: 0, 90, 180, 270
 */

class TemperatureMapOverlay extends HTMLElement {
  setConfig(config) {
    if (!config.image_entity) {
      throw new Error('You must specify image_entity');
    }

    this._config = config;

    if (!this.content) {
      this.innerHTML = `
        <ha-card>
          <div class="card-content" style="padding: 0;">
            <div class="image-container" style="position: relative; display: block; width: 100%; line-height: 0;">
              <img
                id="heatmap-image"
                style="width: 100%; height: auto; display: block; margin: 0;"
              />
              <div
                id="sensor-overlay"
                style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; pointer-events: none;"
              ></div>
            </div>
          </div>
        </ha-card>
      `;
      this.content = this.querySelector('.card-content');
      this.image = this.querySelector('#heatmap-image');
      this.overlay = this.querySelector('#sensor-overlay');

      // Set up ResizeObserver to recalculate sensor positions when image size changes
      this._resizeObserver = new ResizeObserver(() => {
        if (this._hass && this._config) {
          this._renderSensors();
        }
      });
      this._resizeObserver.observe(this.image);
    }
  }

  set hass(hass) {
    const oldHass = this._hass;
    this._hass = hass;

    // Only re-render if relevant entities changed
    if (this._shouldUpdate(oldHass, hass)) {
      this._render();
    }
  }

  _shouldUpdate(oldHass, newHass) {
    if (!oldHass || !this._config) {
      return true;
    }

    // Check if image entity changed
    const oldImageEntity = oldHass.states[this._config.image_entity];
    const newImageEntity = newHass.states[this._config.image_entity];

    if (!oldImageEntity || !newImageEntity) {
      return true;
    }

    // Its state is the time of the last image update
    if (
      oldImageEntity.state !== newImageEntity.state ||
      oldImageEntity.attributes.entity_picture !== newImageEntity.attributes.entity_picture
    ) {
      return true;
    }

    // Check if any sensor entity changed (for overlay updates)
    const sensors = this._config.sensors || newImageEntity.attributes.sensors || [];
    for (const sensor of sensors) {
      const oldSensor = oldHass.states[sensor.entity];
      const newSensor = newHass.states[sensor.entity];
      if (!oldSensor || !newSensor || oldSensor.state !== newSensor.state) {
        return true;
      }
    }

    return false;
  }

  _render() {
    if (!this._hass || !this._config) {
      return;
    }

    // Get image entity
    const entity = this._hass.states[this._config.image_entity];
    if (!entity) {
      this.image.alt = 'Image entity not found';
      return;
    }

    // Set image URL using entity_picture (includes auth token)
    const entityPicture = entity.attributes.entity_picture;
    if (!entityPicture) {
      this.image.alt = 'Image not available';
      return;
    }

    // The picture URL stays the same when the image is updated, so add the update time to it
    const separator = entityPicture.includes('?') ? '&' : '?';
    const imageUrl = `${entityPicture}${separator}state=${encodeURIComponent(entity.state)}`;

    // Only update image src if it changed to avoid unnecessary reloads
    if (this.image.getAttribute('src') !== imageUrl) {
      this.image.src = imageUrl;
    }

    // Wait for image to load before rendering sensors
    this.image.onload = () => {
      this._renderSensors();
    };

    // If image is already loaded (cached), render sensors immediately
    if (this.image.complete && this.image.naturalWidth) {
      this._renderSensors();
    }
  }

  _renderSensors() {
    if (!this._hass || !this._config) {
      return;
    }

    const entity = this._hass.states[this._config.image_entity];
    if (!entity) {
      return;
    }

    // Get sensors and rotation from entity attributes or config
    // Config takes precedence for backwards compatibility
    const sensors = this._config.sensors || entity.attributes.sensors || [];
    const rotation = this._config.rotation !== undefined
      ? this._config.rotation
      : (entity.attributes.rotation || 0);

    // If no sensors configured, just show the image without overlays
    if (!sensors || sensors.length === 0) {
      return;
    }

    // Clear existing sensor overlays
    this.overlay.innerHTML = '';

    const imgNaturalWidth = this.image.naturalWidth;
    const imgNaturalHeight = this.image.naturalHeight;

    if (!imgNaturalWidth || !imgNaturalHeight) {
      return;
    }

    // Render sensor dots using percentage positioning
    sensors.forEach(sensor => {
      const sensorEntity = this._hass.states[sensor.entity];
      if (!sensorEntity) {
        return;
      }

      // Backend already returns coordinates adjusted for padding AND rotation
      // So we use them directly without re-applying rotation transformation
      const x = sensor.x;
      const y = sensor.y;

      // Calculate percentage positions (auto-scales with image)
      // Use the rotated image dimensions (naturalWidth/Height are already rotated)
      const percentX = (x / imgNaturalWidth) * 100;
      const percentY = (y / imgNaturalHeight) * 100;

      // Create sensor dot
      const dot = document.createElement('div');
      dot.style.position = 'absolute';
      dot.style.left = `${percentX}%`;
      dot.style.top = `${percentY}%`;
      dot.style.width = '12px';
      dot.style.height = '12px';
      dot.style.borderRadius = '50%';
      dot.style.backgroundColor = 'rgba(255, 255, 255, 0.8)';
      dot.style.border = '2px solid #333';
      dot.style.transform = 'translate(-50%, -50%)';
      dot.style.cursor = 'pointer';
      dot.style.pointerEvents = 'auto';

      // Add click handler
      dot.addEventListener('click', () => this._handleSensorClick(sensor.entity));

      // Add hover effect
      dot.addEventListener('mouseenter', () => {
        dot.style.backgroundColor = 'rgba(255, 255, 255, 1)';
        dot.style.transform = 'translate(-50%, -50%) scale(1.2)';
      });
      dot.addEventListener('mouseleave', () => {
        dot.style.backgroundColor = 'rgba(255, 255, 255, 0.8)';
        dot.style.transform = 'translate(-50%, -50%)';
      });

      this.overlay.appendChild(dot);
    });
  }

  _handleSensorClick(entityId) {
    const event = new CustomEvent('hass-more-info', {
      detail: { entityId },
      bubbles: true,
      composed: true,
    });
    this.dispatchEvent(event);
  }

  getCardSize() {
    return 3;
  }

  disconnectedCallback() {
    // Clean up ResizeObserver when element is removed
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
    }
  }
}

customElements.define('temperature-map-overlay', TemperatureMapOverlay);

// Inform Home Assistant about the card
window.customCards = window.customCards || [];
window.customCards.push({
  type: 'temperature-map-overlay',
  name: 'Temperature Map Overlay',
  description: 'Display temperature map with clickable sensor overlays',
});

console.info(
  '%c TEMPERATURE-MAP-OVERLAY %c 1.0.0 ',
  'color: white; background: #039be5; font-weight: 700;',
  'color: #039be5; background: white; font-weight: 700;',
);
