document.addEventListener('DOMContentLoaded', function () {
    const dadosFaixas = JSON.parse(document.getElementById('dados-faixas').textContent);
    const dadosFazendas = JSON.parse(document.getElementById('dados-fazendas').textContent);
    const dadosRacas = JSON.parse(document.getElementById('dados-racas').textContent);

    // GRÁFICO 1: FAIXAS DE PESO
    new Chart(document.getElementById('graficoFaixa'), {
        type: 'bar',
        data: {
            labels: dadosFaixas.faixas,
            datasets: [
                {
                    label: 'Santa Bárbara',
                    data: dadosFaixas.santa_barbara,
                    backgroundColor: '#28a745',
                    borderColor: '#1e7e34',
                    borderWidth: 1
                },
                {
                    label: 'Santa Lúcia',
                    data: dadosFaixas.santa_lucia,
                    backgroundColor: '#dc3545',
                    borderColor: '#c82333',
                    borderWidth: 1
                }
            ]
        },
        options: {
            responsive: true,
            plugins: {
                title: {
                    display: true,
                    text: 'Animais por Faixa de Peso (kg)',
                    font: { size: 18 }
                },
                legend: { position: 'top' }
            },
            scales: {
                y: { beginAtZero: true },
                x: { }
            }
        }
    });

    // GRÁFICO 2: FAZENDAS
    new Chart(document.getElementById('graficoFazendas'), {
        type: 'doughnut',
        data: {
            labels: dadosFazendas.labels,
            datasets: [{
                data: dadosFazendas.values,
                backgroundColor: ['#28a745', '#dc3545']
            }]
        }
    });

    // GRÁFICO 3: RAÇAS
    new Chart(document.getElementById('graficoRacas'), {
        type: 'pie',
        data: {
            labels: dadosRacas.labels,
            datasets: [{
                data: dadosRacas.values,
                backgroundColor: ['#28a745', '#007bff', '#ffc107', '#dc3545']
            }]
        }
    });
});