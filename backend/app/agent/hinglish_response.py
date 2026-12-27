from backend.app.agent.discovery_response_guard import NO_MATCH_RESPONSE


def localize_hinglish_discovery(response: str) -> str:
    if response == NO_MATCH_RESPONSE:
        return (
            "Aapki requirements ke hisaab se matching dishes "
            "nahi mili. Aapki diet, allergen aur budget "
            "restrictions unchanged hain. Kya aap koi aur "
            "dish search karna chahenge?"
        )

    replacements = (
        (
            "Here are additional matching dishes",
            "Yeh kuch aur matching dishes hain",
        ),
        (
            "Here are matching dishes",
            "Yeh matching dishes hain",
        ),
        (
            "within the effective budget of",
            "aapke effective budget mein",
        ),
        (
            "Your existing restrictions have not been relaxed.",
            "Aapki existing restrictions unchanged hain.",
        ),
        (
            "Personalized using your previous orders.",
            "Aapke previous orders ke basis par personalized.",
        ),
        (
            "Your current safety and budget constraints still apply.",
            "Aapki safety aur budget restrictions abhi bhi apply hain.",
        ),
        (
            ("Allergen information reflects catalogue records only. "
            "It does not guarantee the absence of allergens, "
            "undeclared ingredients or cross-contamination."),
            ("Allergen information sirf catalogue records par based hai. "
            "Allergens, undeclared ingredients ya cross-contamination "
            "ki absence guaranteed nahi hai."),
        ),
        (
            ("Individual dish prices do not include all possible "
            "checkout charges."),
            ("Dish prices mein sabhi checkout charges included "
            "hona zaroori nahi hai."),
        ),
    )

    for old, new in replacements:
        response = response.replace(old, new)

    return response
