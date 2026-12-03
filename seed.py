"""Datos de ejemplo para la demo: 8 productos con foto y 6 comentarios cada uno.

Uso:
    python seed.py               # carga los datos (solo si la base de datos está vacía)
    python seed.py --force       # los añade aunque ya haya productos
    python seed.py --reanalyze   # vuelve a analizar con IA los comentarios "pendiente"

Con Docker Compose:
    docker compose exec web python seed.py

Si la IA está configurada (ver .env), cada comentario se analiza con IA al crearse;
si no, quedan como "pendiente" y se pueden reanalizar después con --reanalyze.
"""

import asyncio
import sys

from sqlalchemy import func, select

from app.database import SessionLocal, init_db
from app.models import SENTIMIENTO_PENDIENTE, Comment, Product
from app.schemas import CommentCreate, ProductCreate
from app import ai_service
from app.services import catalog

# Pausa entre llamadas a la IA para no superar el límite de peticiones por minuto
# de los planes gratuitos de Gemini y Groq.
PAUSA_IA_SEGUNDOS = 2.2


def foto(photo_id: str) -> str:
    return f"https://images.unsplash.com/photo-{photo_id}?w=800&q=80&auto=format&fit=crop"


PRODUCTOS = [
    {
        "product": {
            "name": "Auriculares inalámbricos Pulse",
            "description": (
                "Auriculares de diadema con Bluetooth 5.3 y cancelación activa de ruido.\n"
                "• Hasta 40 horas de batería (30 con cancelación activada)\n"
                "• Carga rápida: 10 minutos = 4 horas de uso\n"
                "• Almohadillas acolchadas de espuma viscoelástica\n"
                "• Micrófono integrado para llamadas y conexión multipunto\n"
                "• Plegables, con funda de transporte"
            ),
            "price": 89.90,
            "image_url": foto("1505740420928-5e560c06d30e"),
        },
        "comments": [
            ("Lucía Fernández", "El sonido es espectacular, con graves potentes pero sin distorsión. La batería me dura toda la semana yendo y volviendo del trabajo. Muy cómodos.", 5),
            ("Martín Rojas", "Suenan bien y la batería es muy duradera, pero la cancelación de ruido es bastante floja: en el metro se sigue oyendo todo.", 3),
            ("Sofía Herrera", "Se desconectan del móvil cada dos por tres y el micrófono se oye fatal en las llamadas, mis compañeros no me entienden. Los voy a devolver.", 1),
            ("Diego Morales", "Por este precio la calidad de sonido es muy buena y la batería dura muchísimo. Lo único, después de dos horas me aprietan un poco la cabeza.", 4),
            ("Valentina Cruz", "Llegaron en dos días, bien empaquetados. Los uso sobre todo para estudiar.", None),
            ("Andrés Pineda", "Comodísimos, puedo llevarlos horas. La carga rápida es una maravilla. Eso sí, el estuche es enorme y no cabe en la mochila.", 4),
        ],
    },
    {
        "product": {
            "name": "Reloj inteligente Vita",
            "description": (
                "Smartwatch con pantalla AMOLED de 1,8\" siempre activa.\n"
                "• Monitor de frecuencia cardiaca, oxígeno en sangre y sueño\n"
                "• Más de 100 modos deportivos y GPS integrado\n"
                "• Resistente al agua 5 ATM\n"
                "• Notificaciones del móvil y respuesta rápida a mensajes\n"
                "• Batería de hasta 7 días"
            ),
            "price": 149.00,
            "image_url": foto("1546868871-7041f2a55e12"),
        },
        "comments": [
            ("Camila Ortiz", "La pantalla se ve preciosa incluso a pleno sol y el GPS es muy preciso cuando salgo a correr. Estoy encantada.", 5),
            ("Javier Salazar", "La batería no llega ni a 3 días con el GPS activado, muy lejos de los 7 que anuncian. Además la app del móvil es lenta y confusa.", 2),
            ("Daniela Ríos", "Muy bonito y ligero, casi no se nota en la muñeca. El seguimiento del sueño me parece bastante acertado.", 5),
            ("Sebastián Gómez", "Cumple con lo básico: notificaciones, pasos y pulso. Nada extraordinario, pero tampoco tengo quejas.", 3),
            ("Mariana López", "La correa me dio alergia a la semana y el sensor de pulso marca valores raros cuando hago pesas. La pantalla eso sí, preciosa.", 2),
            ("Tomás Vargas", "Lo uso para nadar y aguanta perfectamente el agua. La batería me dura unos 5 días, suficiente para mí.", 4),
        ],
    },
    {
        "product": {
            "name": "Mochila urbana Trek 25L",
            "description": (
                "Mochila de 25 litros para el día a día, la oficina o escapadas cortas.\n"
                "• Tejido repelente al agua y cremalleras selladas\n"
                "• Compartimento acolchado para portátil de hasta 15,6\"\n"
                "• Bolsillo antirrobo en la espalda y puerto USB externo\n"
                "• Espalda transpirable y correas ergonómicas ajustables"
            ),
            "price": 54.99,
            "image_url": foto("1553062407-98eeb64c6a62"),
        },
        "comments": [
            ("Felipe Castro", "Muy cómoda y cabe de todo. Me pilló una tormenta y el portátil salió completamente seco. Gran compra.", 5),
            ("Isabella Medina", "Bonita y resistente, pero las correas se aflojan solas y el puerto USB dejó de funcionar al mes.", 3),
            ("Raúl Jiménez", "El envío tardó casi dos semanas y la cremallera principal vino rota. Una decepción total.", 1),
            ("Gabriela Torres", "Muchos bolsillos y muy bien organizada. El bolsillo antirrobo me da tranquilidad en el transporte público.", 5),
            ("Nicolás Ruiz", "Es impermeable de verdad y la espalda no suda tanto como otras. Para mi gusto es algo pesada vacía.", 4),
            ("Paula Mendoza", "Es tal cual sale en la foto. La uso para ir a la universidad.", None),
        ],
    },
    {
        "product": {
            "name": "Teclado inalámbrico Slim",
            "description": (
                "Teclado compacto ultrafino con distribución en español (incluye la Ñ).\n"
                "• Conexión Bluetooth con hasta 3 dispositivos y cambio con una tecla\n"
                "• Batería recargable por USB-C, hasta 2 meses de uso\n"
                "• Teclas de tijera silenciosas y de bajo perfil\n"
                "• Compatible con Windows, macOS, Android e iOS"
            ),
            "price": 39.90,
            "image_url": foto("1587829741301-dc798b83add3"),
        },
        "comments": [
            ("Laura Gutiérrez", "Escribe suavecito y es muy silencioso, ideal para la oficina. Cambiar entre el portátil y la tablet es instantáneo.", 5),
            ("Mateo Navarro", "Bonito y fino, pero se desconecta solo cada cierto tiempo y tarda en volver a emparejar. Bastante molesto.", 2),
            ("Juliana Peña", "Es muy silencioso y la batería dura un montón: lo cargué hace un mes y sigue al 60%.", 5),
            ("Samuel Aguilar", "Le falta teclado numérico y las flechas son diminutas. Para programar no me sirve.", 2),
            ("Antonia Silva", "Funciona correctamente con mi Mac. Llegó en la fecha prevista.", 3),
            ("Emilio Ramos", "Muy ligero, lo llevo en la mochila sin problema. La batería dura muchísimo. Las teclas se sienten algo duras al principio.", 4),
        ],
    },
    {
        "product": {
            "name": "Botella térmica Aqua 500 ml",
            "description": (
                "Botella de acero inoxidable de doble pared con aislamiento al vacío.\n"
                "• Mantiene bebidas frías 24 h y calientes 12 h\n"
                "• Libre de BPA, tapón de rosca hermético\n"
                "• Acabado mate antideslizante\n"
                "• Capacidad: 500 ml"
            ),
            "price": 19.95,
            "image_url": foto("1602143407151-7111542de6e8"),
        },
        "comments": [
            ("Renata Molina", "El agua sigue fría al día siguiente, de verdad. El acabado mate es precioso y no resbala.", 5),
            ("Lucas Rivas", "Mantiene bien la temperatura, pero el tapón gotea si la llevas tumbada en la mochila. Me mojó los apuntes.", 3),
            ("Victoria Paredes", "Se abolló a la primera caída y la pintura se descascarilló. Para el precio esperaba más resistencia.", 2),
            ("Joaquín Estrada", "Perfecta para el gimnasio, el agua sigue helada después de entrenar. Muy buena relación calidad-precio.", 5),
            ("Elena Campos", "Es de 500 ml, como indica. Color verde oscuro.", None),
            ("Martina Fuentes", "El café sigue caliente hasta media tarde. La boca es estrecha y cuesta un poco limpiarla.", 4),
        ],
    },
    {
        "product": {
            "name": "Lámpara de pie Nordic",
            "description": (
                "Lámpara de pie de estilo nórdico en acero lacado gris grafito.\n"
                "• Pantalla orientable de 360°\n"
                "• Altura: 152 cm, base estable de 28 cm\n"
                "• Casquillo E27 compatible con bombillas LED (no incluida)\n"
                "• Interruptor de pie en el cable"
            ),
            "price": 64.50,
            "image_url": foto("1507473885765-e6ed057f782c"),
        },
        "comments": [
            ("Carolina Rey", "Queda preciosa en el salón, muy elegante. La pantalla orientable es perfecta para leer en el sofá.", 5),
            ("Pablo Domínguez", "El montaje fue un infierno: instrucciones incomprensibles y faltaba un tornillo. Una vez montada está bien.", 2),
            ("Florencia Acosta", "Diseño muy bonito y buena calidad de materiales. Una pena que no incluya la bombilla.", 4),
            ("Ignacio Vera", "La base es poco estable, se tambalea si la tocas sin querer. Con niños en casa no me da confianza.", 2),
            ("Agustina Romero", "Montaje sencillo en diez minutos y el acabado es de muy buena calidad. Recomendable.", 5),
            ("Benjamín Soto", "La lámpara llegó en una caja grande. Mide lo que pone en la descripción.", None),
        ],
    },
    {
        "product": {
            "name": "Silla de diseño Oslo",
            "description": (
                "Silla con carcasa de polipropileno blanco y patas de madera de haya.\n"
                "• Asiento ergonómico con reposabrazos integrados\n"
                "• Varillas metálicas de refuerzo en color negro\n"
                "• Tacos protectores antideslizantes para el suelo\n"
                "• Soporta hasta 120 kg"
            ),
            "price": 79.00,
            "image_url": foto("1505843490538-5133c6c7d0e1"),
        },
        "comments": [
            ("Alejandro Peña", "Muy cómoda y queda genial con la mesa del comedor. Se limpia con un paño en un segundo.", 5),
            ("Natalia Cabrera", "El blanco se mancha muchísimo con la ropa vaquera y ya tiene marcas que no salen.", 2),
            ("Rodrigo Ibáñez", "Bonita, cómoda y fácil de montar: solo hay que atornillar las patas. Muy contento.", 5),
            ("Ximena Flores", "Una de las patas venía más corta y la silla cojea. He pedido el cambio y nadie me responde.", 1),
            ("Hugo Lozano", "Para estar un rato está bien, pero en jornadas largas de teletrabajo acaba siendo incómoda.", 3),
            ("Abril Méndez", "Diseño precioso y materiales de calidad. Compré cuatro y todas llegaron perfectas.", 5),
        ],
    },
    {
        "product": {
            "name": "Taza de cerámica Nube 350 ml",
            "description": (
                "Taza de gres cerámico esmaltado con forma redondeada.\n"
                "• Capacidad: 350 ml\n"
                "• Apta para lavavajillas y microondas\n"
                "• Asa ergonómica y acabado blanco brillante\n"
                "• Hecha a mano: cada pieza puede tener pequeñas variaciones"
            ),
            "price": 12.90,
            "image_url": foto("1514228742587-6b1558fcca3d"),
        },
        "comments": [
            ("Olivia Navarro", "Preciosa y con un tamaño perfecto para el café de la mañana. Mantiene el calor bastante bien.", 5),
            ("Gonzalo Prieto", "Me llegó con el asa rota. El embalaje era una simple bolsa de plástico, sin protección.", 1),
            ("Catalina Vidal", "Muy bonita y se nota la calidad de la cerámica. Aguanta el lavavajillas sin perder brillo.", 5),
            ("Manuel Ortega", "El asa es demasiado pequeña para mis dedos y la taza quema por fuera con el microondas.", 2),
            ("Emma Duarte", "Es una taza blanca normal. Cumple su función.", 3),
            ("Bruno Santana", "La compré para regalar y encantó. Ligera pero resistente.", 4),
        ],
    },
]



async def _pausa_si_analizado(comment: Comment) -> None:
    if comment.sentiment != SENTIMIENTO_PENDIENTE:
        await asyncio.sleep(PAUSA_IA_SEGUNDOS)


async def cargar(force: bool = False) -> None:
    init_db()
    with SessionLocal() as db:
        existentes = db.scalar(select(func.count()).select_from(Product))
        if existentes and not force:
            print(f"La base de datos ya tiene {existentes} productos. Usa --force para añadir los de ejemplo igualmente.")
            return

        if ai_service.is_configured():
            print(f"Analizando comentarios con {ai_service.provider_label()} ({ai_service.get_model()})...")
        else:
            print(f"IA no configurada ({ai_service.provider_label()}): los comentarios quedarán como 'pendiente'.")

        for item in PRODUCTOS:
            product = catalog.create_product(db, ProductCreate(**item["product"]))
            print(f"+ Producto #{product.id}: {product.name}")
            for name, text, rating in item["comments"]:
                comment = await catalog.add_comment(
                    db, product, CommentCreate(customer_name=name, comment=text, rating=rating)
                )
                print(f"    - {name}: {comment.sentiment}")
                await _pausa_si_analizado(comment)

    print("Datos de ejemplo cargados.")


async def reanalizar_pendientes() -> None:
    init_db()
    if not ai_service.is_configured():
        print("IA no configurada: revisa las variables del archivo .env.")
        return
    with SessionLocal() as db:
        pendientes = list(db.scalars(select(Comment).where(Comment.sentiment == SENTIMIENTO_PENDIENTE)))
        print(f"{len(pendientes)} comentarios pendientes. Analizando con {ai_service.provider_label()} ({ai_service.get_model()})...")
        for comment in pendientes:
            await catalog.reanalyze_comment(db, comment)
            estado = comment.sentiment if comment.sentiment != SENTIMIENTO_PENDIENTE else f"pendiente ({comment.analysis_error})"
            print(f"  - #{comment.id} {comment.customer_name}: {estado}")
            await _pausa_si_analizado(comment)


if __name__ == "__main__":
    if "--reanalyze" in sys.argv:
        asyncio.run(reanalizar_pendientes())
    else:
        asyncio.run(cargar(force="--force" in sys.argv))