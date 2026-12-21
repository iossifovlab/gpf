import { Component, OnInit, inject, ChangeDetectionStrategy } from '@angular/core';
import { DatasetsService } from '../datasets/datasets.service';
import { switchMap, take } from 'rxjs/operators';
import { Store } from '@ngrx/store';
import { DatasetHierarchy } from 'app/datasets/datasets';
import { zip } from 'rxjs';
import { selectDatasetId } from 'app/datasets/datasets.state';
import { UsersService } from 'app/users/users.service';

@Component({
  selector: 'gpf-dataset-description',
  templateUrl: './dataset-description.component.html',
  styleUrls: ['./dataset-description.component.css'],
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class DatasetDescriptionComponent implements OnInit {
  private datasetsService = inject(DatasetsService);
  private store = inject(Store);
  private usersService = inject(UsersService);

  public descriptionHierarchy: DatasetHierarchy;
  public editable: boolean;
  public isUserAdmin = false;

  public ngOnInit(): void {
    this.isUserAdmin = this.usersService.cachedUserInfo().isAdministrator;
    const subscription = this.store.select(selectDatasetId).pipe(
      take(1),
      switchMap(datasetIdState => this.datasetsService.getDataset(datasetIdState)),
      switchMap(dataset => {
        this.editable = dataset.descriptionEditable;
        return zip(
          this.datasetsService.getSingleDatasetHierarchy(dataset.id),
          this.datasetsService.getVisibleDatasets()
        );
      }))
      .subscribe(([hierarchy, visibleDatasets]: [DatasetHierarchy, string[]]) => {
        this.setDescriptionsAndVisibility(hierarchy, visibleDatasets);
        this.descriptionHierarchy = hierarchy;
        subscription.unsubscribe();
      });
  }

  public setDescriptionsAndVisibility(hierarchy: DatasetHierarchy, visibleDatasets: string[]): void {
    const subscription = this.datasetsService.getDatasetDescription(hierarchy.id)
      .subscribe(desc => {
        if (visibleDatasets.includes(hierarchy.id)) {
          hierarchy.description = desc;
          hierarchy.visibility = true;
        }
        subscription.unsubscribe();
      });

    for (const child of hierarchy.children) {
      this.setDescriptionsAndVisibility(child, visibleDatasets);
    }
  }

  public getFirstParagraph(text: string): string {
    const paragraphs = text.split('\n\n');

    let result = '';
    if (paragraphs[0].startsWith('#')) {
      const regexp = new RegExp(/^##((?:\n|.)*?)$\n/);
      if (regexp.test(paragraphs[0])) {
        result = paragraphs[0].replace(regexp, '');
      } else {
        result = paragraphs[1] ?? '';
      }
    } else {
      result = paragraphs[0];
    }

    return result.replaceAll('\n', ' ').trim();
  }

  public writeDataset(datasetId: string, text: string): void {
    this.datasetsService.writeDatasetDescription(datasetId, text).pipe(take(1)).subscribe();
  }

  public areChildrenVisible(children: DatasetHierarchy[]): boolean {
    return children.filter(c => c.visibility).length > 0;
  }
}
