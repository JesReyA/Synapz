from uuid import UUID

from pydantic import BaseModel, Field

# Define lo que recibe el endpoint. El material del profesor NO viaja desde el cliente:
# el backend lo lee de `syllabus_topics.material_text` con `topic_id` (Regla de Oro, API_CONTRACT.md §2.5.1).
class FeynChatRequest(BaseModel):
    classroom_id: UUID
    topic_id: UUID

    # Explicación acumulada del alumno
    student_explanation: str = Field(min_length=1, max_length=8000)

# Indica lo que se debe recibir del modelo, se explica como este debe comportarse
class FeynChatResponse(BaseModel):
    #Respuesta del modelo y como debe responder
    reply: str = Field(description="Respuesta socrática de Feyn fingiendo duda por si falta algo.")
    
    #Porcentaje o puntución que se genera dependiendo del conoceimiento que se presenta de tema
    mastery_score: str = Field(description="Porcentaje entero de dominio demostrado, estrictamente entre 0 y 100.")
    
    #Lista de conceptos que el alumno no explicó
    missing_concepts: list[str] = Field(description="Conceptos clave del profesor que el alumno no explicó.")
