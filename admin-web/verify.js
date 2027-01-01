const result = document.querySelector('#result');
const id = new URLSearchParams(location.search).get('id');
fetch('/api/ticket/' + encodeURIComponent(id || ''))
  .then(r => { if (!r.ok) throw Error(); return r.json(); })
  .then(t => {
    result.textContent = 'Boleto ' + t.number + ' · ' + t.day + ' · ' + t.origin_name +
      ' → ' + t.destination_name + ' · $ ' + (t.cents / 100).toFixed(2) +
      ' · ' + (t.void_reason ? 'Anulado' : 'Registrado');
  })
  .catch(() => { result.textContent = 'Boleto no encontrado'; });
