"""Carga datos de ejemplo: 3 productos con varios comentarios.

Uso:
    python seed.py            # solo si la base de datos está vacía
    python seed.py --force    # añade los datos aunque ya haya productos

Si GROQ_API_KEY está configurada, cada comentario se analiza con IA al crearse;
si no, quedan como "pendiente" y se pueden reanalizar desde la web.
"""

import sys

from sqlalchemy import func, select

from app.database import SessionLocal, init_db
from app.models import Product
from app.schemas import CommentCreate, ProductCreate
from app.services import ai_analyzer, catalog

PRODUCTOS = [
    {
        "product": {
            "name": "Auriculares inalámbricos Pulse",
            "description": "Auriculares Bluetooth 5.3 con cancelación activa de ruido y hasta 30 horas de batería con el estuche.",
            "price": 59.90,
            "image_url": "https://picsum.photos/seed/auriculares/600/450",
        },
        "comments": [
            ("Lucía", "El sonido es buenísimo y la batería me dura toda la semana. Muy cómodos incluso en viajes largos.", 5),
            ("Martín", "Suenan bien, pero la cancelación de ruido es floja y el estuche se raya enseguida.", 3),
            ("Sofía", "Se desconectan del móvil cada dos por tres. Además el micrófono se oye fatal en las llamadas.", 2),
            ("Diego", "Batería duradera y buena calidad de sonido por este precio. Lo recomiendo.", 4),
        ],
    },
    {
        "product": {
            "name": "Cafetera de goteo Aroma 12",
            "description": "Cafetera programable para 12 tazas con jarra de vidrio, placa calefactora y filtro permanente.",
            "price": 34.50,
            "image_url": "https://picsum.photos/seed/cafetera/600/450",
        },
        "comments": [
            ("Carmen", "Hace un café muy rico y la programación es muy fácil de usar. Me despierto con el café listo.", 5),
            ("Andrés", "La jarra gotea al servir y la placa no mantiene el café caliente más de media hora.", 2),
            ("Paula", "Cumple. Llegó en el plazo indicado.", None),
        ],
    },
    {
        "product": {
            "name": "Mochila urbana Trek 25L",
            "description": "Mochila impermeable de 25 litros con compartimento acolchado para portátil de 15\" y puerto USB.",
            "price": 42.00,
            "image_url": "https://picsum.photos/seed/mochila/600/450",
        },
        "comments": [
            ("Javier", "Muy cómoda, cabe de todo y aguantó una tormenta sin que se mojara el portátil.", 5),
            ("Elena", "Bonita y resistente, pero las correas se aflojan solas y el puerto USB dejó de funcionar al mes.", 3),
            ("Raúl", "El envío tardó casi dos semanas y la cremallera vino rota. Una decepción.", 1),
        ],
    },
]


def main(force: bool = False) -> None:
    init_db()
    with SessionLocal() as db:
        existentes = db.scalar(select(func.count()).select_from(Product))
        if existentes and not force:
            print(f"La base de datos ya tiene {existentes} productos. Usa --force para añadir los de ejemplo igualmente.")
            return

        if ai_analyzer.is_configured():
            print(f"Analizando comentarios con Groq ({ai_analyzer.get_model()})...")
        else:
            print("GROQ_API_KEY no configurada: los comentarios quedarán como 'pendiente'.")

        for item in PRODUCTOS:
            product = catalog.create_product(db, ProductCreate(**item["product"]))
            print(f"+ Producto #{product.id}: {product.name}")
            for name, text, rating in item["comments"]:
                comment = catalog.add_comment(
                    db, product, CommentCreate(customer_name=name, comment=text, rating=rating)
                )
                print(f"    - {name}: {comment.sentiment}")

    print("Datos de ejemplo cargados.")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
