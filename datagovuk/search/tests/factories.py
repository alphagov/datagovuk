import uuid

import factory


class OrganisationFactory(factory.DictFactory):
    uuid = factory.LazyFunction(lambda: str(uuid.uuid4()))
    slug = factory.Sequence(lambda n: f"organisation-{n}")
    name = factory.LazyAttribute(lambda o: o.slug.replace("-", " ").title())


class ResourceFactory(factory.DictFactory):
    uuid = factory.LazyFunction(lambda: str(uuid.uuid4()))
    name = factory.Sequence(lambda n: f"Resource {n}")
    url = factory.Sequence(lambda n: f"https://example.com/resource-{n}.csv")
    format = "CSV"
    resource_type = "data-link"
    size = None
    created_at = "2024-01-02T03:04:05+00:00"
    last_modified = "2025-06-07T08:09:10+00:00"


class DatasetFactory(factory.DictFactory):
    """
    Builds a document for the `datasets` index.
    """

    uuid = factory.LazyFunction(lambda: str(uuid.uuid4()))
    slug = factory.Sequence(lambda n: f"dataset-{n}")
    title = factory.LazyAttribute(lambda o: o.slug.replace("-", " ").title())
    description_raw = factory.LazyAttribute(lambda o: f"Raw description for {o.title}")
    description = factory.LazyAttribute(lambda o: f"Description for {o.title}")
    organisations = factory.LazyFunction(lambda: [OrganisationFactory()])
    topic_slug = None
    topic = None
    licence = None
    licence_custom = None
    contact_email = None
    foi_email = None
    foi_web = None
    additional_information = factory.LazyFunction(list)
    is_harvested = False
    created_at = "2024-01-02T03:04:05+00:00"
    updated_at = "2025-06-07T08:09:10+00:00"
    resources = factory.LazyFunction(lambda: [ResourceFactory()])
    resources_formats = factory.LazyAttribute(lambda o: list({resource["format"] for resource in o.resources}))
    resources_count = factory.LazyAttribute(lambda o: len(o.resources))


class CollectionFactory(factory.DictFactory):
    """
    Builds a document for the `collections` index.
    """

    uuid = factory.LazyFunction(lambda: str(uuid.uuid4()))
    slug = factory.Sequence(lambda n: f"collection-topic-{n}")
    collection = factory.Sequence(lambda n: f"collection-{n}")
    title = factory.LazyAttribute(lambda o: o.slug.replace("-", " ").title())
    description_raw = factory.LazyAttribute(lambda o: f"Raw description for {o.title}")
    description = factory.LazyAttribute(lambda o: f"Description for {o.title}")
    organisations = factory.LazyFunction(lambda: [OrganisationFactory()])
    topic_slug = None
    formats = factory.LazyFunction(list)
    created_at = "2024-01-02T03:04:05+00:00"
    updated_at = "2025-06-07T08:09:10+00:00"
